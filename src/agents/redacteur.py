"""Rédacteur agent (Step 15a): writes a short report whose numbers all come from tool outputs.

Graph:  START -> recall -> agent <-> tools -> agent ... -> check -> END
  agent  : the model reads tools (sim_list_runs, sim_get_budget_account) and writes a draft with {{key:fmt}} placeholders.
  check  : FEEDBACK LOOP. grounding.check_report refuses drafts with bare numbers, unknown keys or formats;
           the problems go back to the model (up to max_retries). If it never complies, NO report is produced.
  render : done in code (grounding.render_report): the numbers and the dev banner are inserted by code.
The Rédacteur has a read-only tool subset: it cannot launch runs.
"""
from __future__ import annotations

from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from src.agents.grounding import FORMATS, build_facts, check_report, render_report
from src.agents.simulateur import _json, parse_registry, summarize_registry

REDACTEUR_TOOLS = {"sim_list_runs", "sim_get_budget_account"}

SYSTEM_PROMPT = (
    "Tu es le Rédacteur. Tu rédiges en français un court rapport sur les runs demandés, en t'appuyant "
    "UNIQUEMENT sur les sorties des outils sim_list_runs et sim_get_budget_account (appelle-les d'abord ; tu ne peux "
    "pas lancer de run). RÈGLE ABSOLUE : tu n'écris jamais un chiffre toi-même. Chaque valeur chiffrée est un "
    "marqueur {{clé:format}} que le code remplacera. Clés : budget.<label>.<run_id>.<scénario>.<champ> "
    "(champs de budget_account), diag.<label>.<run_id>.<scénario>.<champ> (diagnostics), "
    "run.<label>.<paramètre> (paramètres de sim_list_runs), impact.<label>.<scénario>.<indicateur> (indicateurs de "
    "l'Analyste, quand ils sont fournis dans la tâche), analysis.<label>.person_basis (texte). Formats : " + ", ".join(sorted(FORMATS)) + ". "
    "Exemple : « S3 utilise {{budget.run_0001.R1.S3.budget_utilization:pct1}} du budget. » Seuls les "
    "identifiants (run_0001, R1, S3, D9) peuvent contenir des chiffres. Ne présente jamais un run de "
    "développement comme un résultat. Pas de causalité ni de prévision : décris ce que les outils montrent. "
    "N'écris aucun nombre, ni en chiffres ni en lettres (ne cite pas la durée de 12 mois : dis « l'année "
    "simulée »)."
)


class RedState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    retries: int
    steps: int
    status: str
    problems: list[str]
    report: str


def initial_state(task: str) -> RedState:
    return {"messages": [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=task)],
            "retries": 0, "steps": 0, "status": "running", "problems": [], "report": ""}


def build_redacteur_graph(llm, tools, *, max_steps: int = 12, max_retries: int = 2, checkpointer=None):
    allowed = [t for t in tools if t.name in REDACTEUR_TOOLS]
    by_name = {t.name: t for t in allowed}
    llm_with_tools = llm.bind_tools(allowed)

    async def recall(state: RedState) -> dict:
        tool = by_name.get("sim_list_runs")
        try:
            text = summarize_registry(parse_registry(await tool.ainvoke({}))) if tool else "MEMORY: sim_list_runs unavailable."
        except Exception as err:
            text = f"MEMORY: could not read the run registry ({type(err).__name__}: {err})."
        return {"messages": [HumanMessage(content=text)]}

    async def agent(state: RedState) -> dict:
        if state["steps"] >= max_steps:
            return {"status": "step_limit", "messages": [AIMessage(content=f"Stopped: step limit ({max_steps}).")]}
        reply = await llm_with_tools.ainvoke(state["messages"])
        return {"messages": [reply], "steps": state["steps"] + 1}

    def after_agent(state: RedState) -> str:
        if state["status"] == "step_limit":
            return END
        return "tools" if getattr(state["messages"][-1], "tool_calls", None) else "check"

    def check(state: RedState) -> dict:
        facts = build_facts(state["messages"])
        draft = state["messages"][-1].content
        draft = draft if isinstance(draft, str) else "".join(
            b.get("text", "") if isinstance(b, dict) else str(b) for b in draft)
        problems = check_report(draft, facts)
        if not problems:
            return {"status": "complete", "problems": [], "report": render_report(draft, facts)}
        if state["retries"] < max_retries:
            return {"status": "retry", "retries": state["retries"] + 1, "problems": problems,
                    "messages": [HumanMessage(content="Report refused by the number check. Fix and rewrite the "
                                                      "whole report. Problems: " + " | ".join(problems))]}
        return {"status": "ungrounded", "problems": problems, "report": ""}

    graph = StateGraph(RedState)
    graph.add_node("recall", recall)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(allowed, handle_tool_errors=True))
    graph.add_node("check", check)
    graph.add_edge(START, "recall")
    graph.add_edge("recall", "agent")
    graph.add_conditional_edges("agent", after_agent, {"tools": "tools", "check": "check", END: END})
    graph.add_edge("tools", "agent")
    graph.add_conditional_edges("check", lambda s: "agent" if s["status"] == "retry" else END,
                                {"agent": "agent", END: END})
    return graph.compile(checkpointer=checkpointer)
