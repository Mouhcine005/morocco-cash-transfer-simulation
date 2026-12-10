"""Analyste agent of the common graph: a language model that drives Person 1's analysis tools (ana_*).

Graph:  START -> agent <-> tools -> bookkeep -> agent ... -> gate -> END
  agent    : the model decides which analysis tool to call next and writes a short reading of the results.
  tools    : executes the calls. DATA ARGUMENTS ARE PINNED BY CODE (paths, population, budget, weighting basis):
             the model chooses WHEN to call a tool and interprets the result, but cannot point a tool at another
             file or invent a budget (a real Gemini test of Person 1's agent did exactly that).
             The sensitive tool ana_publish_metrics goes through a HUMAN APPROVAL: the terminal asks yes/no; only on
             yes does the code run Person 1's `confirm approve` command and call the tool again with the token.
  bookkeep : deterministic record of which analysis tools succeeded.
  gate     : FEEDBACK LOOP. The agent may not finish before check_simulation, read_run_metadata and
             compute_metrics have all succeeded: it is sent back (up to max_gate_retries), then flagged "incomplete".
Every number comes from Person 1's tested code; the model never computes one.
"""
from __future__ import annotations

import asyncio
import json
from typing import Annotated, Awaitable, Callable, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode  # noqa: F401  (kept for symmetry with the other agents)

from src.agents.simulateur import _as_text, _json
from src.orchestration.staging import Staged

REQUIRED = ("ana_check_simulation", "ana_read_run_metadata", "ana_compute_metrics")
Approver = Callable[[dict], "bool | Awaitable[bool]"]
TokenIssuer = Callable[[str], "tuple[bool, str] | Awaitable[tuple[bool, str]]"]

SYSTEM_PROMPT = (
    "Tu es l'Analyste-Impact-Distributionnel. Tu pilotes les outils d'analyse de la Personne 1 (préfixe ana_) sur "
    "UN run de simulation déjà préparé. Les arguments de données (fichiers, population, budget, base de poids) sont "
    "fixés par le système : tu choisis seulement quels outils appeler et dans quel ordre. Ordre attendu : "
    "ana_check_population, ana_check_simulation, ana_read_run_metadata, ana_compute_metrics. Tu n'écris JAMAIS un "
    "chiffre toi-même et tu ne recalcules rien : tout vient des outils. Si un outil refuse, explique pourquoi et "
    "n'insiste pas avec d'autres valeurs. N'appelle ana_publish_metrics que si la demande l'exige explicitement : "
    "dans ce cas utilise confirmed=true ; un humain devra alors approuver, tu ne fournis jamais de jeton. Termine par "
    "un court résumé en français : ce qui a été vérifié, les avertissements (groupes à effectif faible, base de "
    "poids), sans reprendre de valeurs chiffrées."
)


class AnaState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    ok_tools: list[str]
    gate_retries: int
    steps: int
    status: str


def initial_state(task: str) -> AnaState:
    return {"messages": [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=task)],
            "ok_tools": [], "gate_retries": 0, "steps": 0, "status": "running"}


def pins_for(tool: str, s: Staged, publish: bool = False) -> dict:
    """Arguments that code, not the model, decides for each analysis tool."""
    common = {"simulation_path": s.results_rel, "population_path": s.population_rel}
    metrics = {**common, "annual_budget": s.annual_budget, "budget_basis": "weighted", "person_weights_path": None}
    return {
        "ana_check_population": {"path": s.population_rel},
        "ana_check_simulation": common,
        "ana_read_run_metadata": {"path": s.metadata_rel, "population_path": s.population_rel},
        "ana_compute_metrics": metrics,
        "ana_publish_metrics": {**metrics, "out_dir": s.export_rel},
    }.get(tool, {})


def _is_ok(msg: ToolMessage) -> bool:
    if msg.status == "error":
        return False
    data = _json(msg.content)
    return isinstance(data, dict) and data.get("ok") is True


def build_analyste_graph(llm, tools, staged: Staged, *, approver: Approver | None = None,
                         token_issuer: TokenIssuer | None = None, max_steps: int = 14,
                         max_gate_retries: int = 2, checkpointer=None):
    allowed = [t for t in tools if t.name.startswith("ana_")]
    by_name = {t.name: t for t in allowed}
    llm_with_tools = llm.bind_tools(allowed)

    async def call(tc: dict, args: dict) -> ToolMessage:
        tool = by_name.get(tc["name"])
        if tool is None:
            return ToolMessage(content=f"ERREUR : outil inconnu {tc['name']}", tool_call_id=tc["id"],
                               name=tc["name"], status="error")
        try:
            msg = await tool.ainvoke({"name": tc["name"], "args": args, "id": tc["id"], "type": "tool_call"})
        except Exception as err:              # error goes back to the model as text, the session does not crash
            return ToolMessage(content=f"ERREUR TECHNIQUE : {err}", tool_call_id=tc["id"], name=tc["name"],
                               status="error")
        msg.content = _as_text(msg.content)  # plain text: some models mishandle lists of content blocks
        return msg

    async def guarded_publish(tc: dict, args: dict, messages: list[BaseMessage]) -> ToolMessage:
        if not args.get("confirmed"):
            return await call(tc, args)       # preview only: his tool writes nothing without confirmed=true
        prior_metrics = next((m for m in reversed(messages) if isinstance(m, ToolMessage)
                              and m.name == "ana_compute_metrics" and _is_ok(m)), None)
        request = {"tool": tc["name"], "args": {k: v for k, v in args.items() if k != "confirmation_token"},
                   "preview": _json(prior_metrics.content) if prior_metrics else None}
        verdict = approver(request) if approver else False
        approved = bool(await verdict) if asyncio.iscoroutine(verdict) else bool(verdict)
        if not approved:
            return ToolMessage(content=json.dumps({"ok": False, "status": "denied_by_human",
                                                   "message": "Un humain a refusé la publication : rien n'a été écrit."}),
                               tool_call_id=tc["id"], name=tc["name"])
        first = await call(tc, {**args, "confirmation_token": None})   # opens a pending request on his side
        data = _json(first.content)
        rid = data.get("confirmation_request_id") if isinstance(data, dict) else None
        if not rid:
            return first
        issued = token_issuer(rid) if token_issuer else (False, "no token issuer configured")
        ok, detail = await issued if asyncio.iscoroutine(issued) else issued
        if not ok:
            return ToolMessage(content=json.dumps({"ok": False, "status": "approval_failed", "message": detail}),
                               tool_call_id=tc["id"], name=tc["name"])
        return await call(tc, {**args, "confirmation_token": rid})

    async def agent(state: AnaState) -> dict:
        if state["steps"] >= max_steps:
            return {"status": "step_limit", "messages": [AIMessage(content=f"Stopped: step limit ({max_steps}).")]}
        reply = await llm_with_tools.ainvoke(state["messages"])
        return {"messages": [reply], "steps": state["steps"] + 1}

    def after_agent(state: AnaState) -> str:
        if state["status"] == "step_limit":
            return END
        return "tools" if getattr(state["messages"][-1], "tool_calls", None) else "gate"

    async def tools_node(state: AnaState) -> dict:
        out = []
        for tc in state["messages"][-1].tool_calls:
            args = {**tc["args"], **pins_for(tc["name"], staged)}
            out.append(await (guarded_publish(tc, args, state["messages"]) if tc["name"] == "ana_publish_metrics" else call(tc, args)))
        return {"messages": out}

    def bookkeep(state: AnaState) -> dict:
        done = [m.name for m in state["messages"] if isinstance(m, ToolMessage) and _is_ok(m)]
        return {"ok_tools": list(dict.fromkeys(done))}

    def gate(state: AnaState) -> dict:
        missing = [t for t in REQUIRED if t not in state["ok_tools"]]
        if not missing:
            return {"status": "complete"}
        if state["gate_retries"] < max_gate_retries:
            return {"status": "gate_retry", "gate_retries": state["gate_retries"] + 1,
                    "messages": [HumanMessage(content=(
                        f"Not finished: these analysis steps have not succeeded yet: {missing}. Call them now "
                        "(arguments are fixed by the system) before your final answer."))]}
        return {"status": f"incomplete: {missing}"}

    graph = StateGraph(AnaState)
    graph.add_node("agent", agent)
    graph.add_node("tools", tools_node)
    graph.add_node("bookkeep", bookkeep)
    graph.add_node("gate", gate)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges("agent", after_agent, {"tools": "tools", "gate": "gate", END: END})
    graph.add_edge("tools", "bookkeep")
    graph.add_edge("bookkeep", "agent")
    graph.add_conditional_edges("gate", lambda s: "agent" if s["status"] == "gate_retry" else END,
                                {"agent": "agent", END: END})
    return graph.compile(checkpointer=checkpointer)


def analysis_from_messages(messages) -> dict:
    """What the Rédacteur needs, extracted by code from the Analyste's ToolMessages."""
    out: dict = {}
    for m in messages:
        if not isinstance(m, ToolMessage) or not _is_ok(m):
            continue
        data = _json(m.content)
        if m.name == "ana_compute_metrics":
            out["compute_metrics"] = data
        elif m.name == "ana_read_run_metadata":
            out["run_metadata"] = data
        elif m.name == "ana_check_simulation":
            out["check_simulation"] = data
        elif m.name == "ana_publish_metrics":
            out["publish"] = data
    return out
