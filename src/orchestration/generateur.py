"""Générateur-Population agent of the common graph: a language model that drives Person 1's population tools (pop_*).

Its job in the chain is a CHECK, never a write: it verifies that the raw ENCDM 2014 files are there, inspects them, and
asks pop_build_population for a PREVIEW (computed and validated in memory) to confirm that population.csv can be
rebuilt from the raw data and is IDENTICAL to the file the simulation is played on. Writing population.csv stays a
separate, human-approved action of Person 1's own agent (python -m src.agents.run_generateur --reconstruire).

Graph:  START -> agent <-> tools -> bookkeep -> agent ... -> gate -> END  (same shape as the Analyste)
  tools   : arguments are pinned by code (confirmed=False, no token, min_cell=500); the write tool cannot be armed, and
            pop_build_sensitivity_population (which writes files) is not even offered.
  gate    : FEEDBACK LOOP. The agent may not finish before pop_list_raw_files, pop_inspect_data and a pop_build_population
            preview have all produced a result (sent back up to max_gate_retries times, then flagged "incomplete").
pop_compare_rgph is allowed but not required: it needs the RGPH file, which is not in the repository.
"""
from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from src.agents.simulateur import _as_text, _json

TOOLS = ("pop_list_raw_files", "pop_inspect_data", "pop_compare_rgph", "pop_build_population")
REQUIRED = ("pop_list_raw_files", "pop_inspect_data", "pop_build_population")

SYSTEM_PROMPT = (
    "Tu es l'agent Générateur-Population. Tu pilotes les outils de la Personne 1 (préfixe pop_) qui contrôlent "
    "l'ENCDM 2014 et vérifient la population. Tu ne calcules ni ne devines jamais un chiffre : tu cites uniquement les "
    "valeurs renvoyées par les outils. Ordre : pop_list_raw_files, pop_inspect_data, pop_compare_rgph (le RGPH est "
    "absent du dépôt : une erreur à cet endroit est normale, signale-la sans insister), puis pop_build_population SANS "
    "confirmation pour l'aperçu. Les arguments sont fixés par le système et aucune écriture n'est possible dans cette "
    "session. Signale toute erreur et tout avertissement. Les lignes de population.csv sont des ménages, pas des "
    "individus : écris « ménages ». Termine par un court résumé en français, sans reprendre de valeurs chiffrées, et "
    "n'annonce jamais une action que tu n'as pas exécutée."
)


class GenState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    done_tools: list[str]
    gate_retries: int
    steps: int
    status: str


def initial_state(task: str) -> GenState:
    return {"messages": [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=task)],
            "done_tools": [], "gate_retries": 0, "steps": 0, "status": "running"}


PINS = {"pop_build_population": {"confirmed": False, "confirmation_token": None},
        "pop_inspect_data": {"min_cell": 500}}


def _produced_result(msg: ToolMessage) -> bool:
    """True when the tool did its job: ok, or (for the build) a preview computed and validated in memory."""
    if msg.status == "error":
        return False
    data = _json(msg.content)
    if not isinstance(data, dict):
        return False
    if msg.name == "pop_build_population":
        return isinstance(data.get("preview"), dict)
    return data.get("ok") is True


def build_generateur_graph(llm, tools, *, max_steps: int = 12, max_gate_retries: int = 2, checkpointer=None):
    allowed = [t for t in tools if t.name in TOOLS]
    by_name = {t.name: t for t in allowed}
    llm_with_tools = llm.bind_tools(allowed)

    async def agent(state: GenState) -> dict:
        if state["steps"] >= max_steps:
            return {"status": "step_limit", "messages": [AIMessage(content=f"Stopped: step limit ({max_steps}).")]}
        reply = await llm_with_tools.ainvoke(state["messages"])
        return {"messages": [reply], "steps": state["steps"] + 1}

    def after_agent(state: GenState) -> str:
        if state["status"] == "step_limit":
            return END
        return "tools" if getattr(state["messages"][-1], "tool_calls", None) else "gate"

    async def tools_node(state: GenState) -> dict:
        out = []
        for tc in state["messages"][-1].tool_calls:
            tool = by_name.get(tc["name"])
            if tool is None:
                out.append(ToolMessage(content=f"ERREUR : outil non disponible dans cette session : {tc['name']}",
                                       tool_call_id=tc["id"], name=tc["name"], status="error"))
                continue
            args = {**tc["args"], **PINS.get(tc["name"], {})}
            try:
                msg = await tool.ainvoke({"name": tc["name"], "args": args, "id": tc["id"], "type": "tool_call"})
            except Exception as err:
                msg = ToolMessage(content=f"ERREUR TECHNIQUE : {err}", tool_call_id=tc["id"], name=tc["name"],
                                  status="error")
            msg.content = _as_text(msg.content)
            out.append(msg)
        return {"messages": out}

    def bookkeep(state: GenState) -> dict:
        done = [m.name for m in state["messages"] if isinstance(m, ToolMessage) and _produced_result(m)]
        return {"done_tools": list(dict.fromkeys(done))}

    def gate(state: GenState) -> dict:
        missing = [t for t in REQUIRED if t not in state["done_tools"]]
        if not missing:
            return {"status": "complete"}
        if state["gate_retries"] < max_gate_retries:
            return {"status": "gate_retry", "gate_retries": state["gate_retries"] + 1,
                    "messages": [HumanMessage(content=(
                        f"Not finished: these checks have not produced a result yet: {missing}. Call them now "
                        "(arguments are fixed by the system) before your final answer."))]}
        return {"status": f"incomplete: {missing}"}

    g = StateGraph(GenState)
    g.add_node("agent", agent)
    g.add_node("tools", tools_node)
    g.add_node("bookkeep", bookkeep)
    g.add_node("gate", gate)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", after_agent, {"tools": "tools", "gate": "gate", END: END})
    g.add_edge("tools", "bookkeep")
    g.add_edge("bookkeep", "agent")
    g.add_conditional_edges("gate", lambda s: "agent" if s["status"] == "gate_retry" else END, {"agent": "agent", END: END})
    return g.compile(checkpointer=checkpointer)


def check_from_messages(messages) -> dict:
    """What the supervisor needs, extracted by code from the tool results: the build preview statistics."""
    out: dict = {}
    for m in messages:
        if isinstance(m, ToolMessage) and m.status != "error":
            data = _json(m.content)
            if m.name == "pop_build_population" and isinstance(data, dict) and isinstance(data.get("preview"), dict):
                out["preview"] = data["preview"]
            elif m.name == "pop_list_raw_files" and isinstance(data, dict) and data.get("ok"):
                out["raw_files"] = data
            elif m.name == "pop_inspect_data" and isinstance(data, dict) and data.get("ok"):
                out["inspection"] = data
    return out
