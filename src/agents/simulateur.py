"""Simulateur-Comportements agent (Step 14): a LangGraph graph around a language model and the MCP tools.

Graph:   START -> recall -> agent <-> tools -> bookkeep -> agent ... -> gate -> END
  recall    : MEMORY. Reads the run registry (sim_list_runs) and tells the agent what already exists.
  agent     : the model decides which tool to call next (or that it is done).
  tools     : executes the tool calls. Refusals/errors come back to the model as text (feedback loop 1).
  bookkeep  : deterministic bookkeeping of which runs were created and which passed sim_validate_output.
  gate      : FEEDBACK LOOP 2. The agent may not finish while a run of this session is unvalidated:
              it is sent back (up to max_gate_retries), then the session ends flagged "unvalidated".
Guardrails in code, not in the prompt: step limit, tool-side argument validation (src/agent_tools/core.py),
and the model never computes numbers: it only calls tools and reads what they return.
"""
from __future__ import annotations

import json
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.prebuilt import ToolNode

from src.agent_tools.core import SIMULATEUR_PROMPT

SYSTEM_PROMPT = SIMULATEUR_PROMPT + (
    " Règles de session : (1) tout run que tu crées doit être validé avec sim_validate_output avant ta réponse "
    "finale ; (2) si un outil refuse un argument que l'utilisateur a demandé explicitement, ne le remplace "
    "PAS par une autre valeur : ne lance rien d'autre, explique le refus et la plage autorisée, et demande "
    "à l'utilisateur. Tu ne corriges que les arguments que tu as choisis toi-même ; (3) ne lance jamais "
    "mode='report' ; (4) si l'utilisateur ne donne pas un paramètre, reprends celui du dernier run du "
    "registre si possible et dis clairement quelles valeurs tu as choisies toi-même ; (5) conclus par un "
    "court résumé qui cite les labels de run."
)


class SimState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    runs_created: list[str]
    validated: list[str]
    gate_retries: int
    steps: int
    status: str


def initial_state(task: str) -> SimState:
    return {"messages": [SystemMessage(content=SYSTEM_PROMPT), HumanMessage(content=task)],
            "runs_created": [], "validated": [], "gate_retries": 0, "steps": 0, "status": "running"}


def _as_text(content) -> str:
    """ToolMessage content can be a string or a list of content blocks (MCP adapter)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


def _json(content):
    try:
        return json.loads(_as_text(content))
    except (ValueError, TypeError):
        return None


def parse_registry(raw) -> list[dict]:
    """Registry entries from whatever sim_list_runs returned: a real list (in-process tools) or a list of MCP
    text blocks (FastMCP sends one block per list element, or one block holding the whole JSON list)."""
    if isinstance(raw, str):
        raw = _json(raw)
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw:
        if isinstance(item, dict) and item.get("type") == "text" and "text" in item:
            item = _json(item["text"])
        if isinstance(item, list):
            out.extend(x for x in item if isinstance(x, dict) and "label" in x)
        elif isinstance(item, dict) and "label" in item:
            out.append(item)
    return out


def summarize_registry(entries: list[dict], limit: int = 10) -> str:
    if not entries:
        return "MEMORY (run registry): empty, no run has been recorded yet."
    lines = []
    for e in entries[-limit:]:
        p = e.get("params", {})
        tail = f"error: {e['error']}" if e.get("status") == "failed" else f"mode={e.get('mode')}"
        lines.append(f"- {e['label']} [{e['status']}] budget_fraction={p.get('budget_fraction')} "
                     f"share={p.get('share')} replications={p.get('replications')} "
                     f"seed={p.get('base_seed')} target={p.get('target')} {tail}")
    return f"MEMORY (run registry, {len(entries)} attempt(s) so far, last {len(lines)} shown):\n" + "\n".join(lines)


def build_simulateur_graph(llm, tools, *, max_steps: int = 12, max_gate_retries: int = 2, checkpointer=None):
    by_name = {t.name: t for t in tools}
    llm_with_tools = llm.bind_tools(tools)

    async def recall(state: SimState) -> dict:
        tool = by_name.get("sim_list_runs")
        if tool is None:
            return {"messages": [HumanMessage(content="MEMORY: sim_list_runs is not available.")]}
        try:
            raw = await tool.ainvoke({})
            text = summarize_registry(parse_registry(raw))
        except Exception as err:           # memory failure must not stop the session, but must be visible
            text = f"MEMORY: could not read the run registry ({type(err).__name__}: {err})."
        return {"messages": [HumanMessage(content=text)]}

    async def agent(state: SimState) -> dict:
        if state["steps"] >= max_steps:
            return {"status": "step_limit",
                    "messages": [AIMessage(content=f"Stopped: step limit ({max_steps}) reached.")]}
        reply = await llm_with_tools.ainvoke(state["messages"])
        return {"messages": [reply], "steps": state["steps"] + 1}

    def after_agent(state: SimState) -> str:
        if state["status"] == "step_limit":
            return END
        return "tools" if getattr(state["messages"][-1], "tool_calls", None) else "gate"

    def bookkeep(state: SimState) -> dict:
        created, validated = [], []
        for m in state["messages"]:
            if not isinstance(m, ToolMessage) or m.status == "error":
                continue
            data = _json(m.content)
            if not isinstance(data, dict):
                continue
            if m.name == "sim_run_scenario" and data.get("status") == "ok" and data.get("label"):
                created.append(data["label"])
            if m.name == "sim_validate_output" and data.get("passed") is True and data.get("label"):
                validated.append(data["label"])
        return {"runs_created": list(dict.fromkeys(created)), "validated": list(dict.fromkeys(validated))}

    def gate(state: SimState) -> dict:
        pending = [label for label in state["runs_created"] if label not in state["validated"]]
        if not pending:
            return {"status": "complete"}
        if state["gate_retries"] < max_gate_retries:
            return {"status": "gate_retry", "gate_retries": state["gate_retries"] + 1,
                    "messages": [HumanMessage(content=(
                        f"Not finished: {pending} not validated yet. Call sim_validate_output for each of them "
                        "(and fix the cause if validation fails) before giving your final answer."))]}
        return {"status": f"unvalidated: {pending}"}

    graph = StateGraph(SimState)
    graph.add_node("recall", recall)
    graph.add_node("agent", agent)
    graph.add_node("tools", ToolNode(tools, handle_tool_errors=True))
    graph.add_node("bookkeep", bookkeep)
    graph.add_node("gate", gate)
    graph.add_edge(START, "recall")
    graph.add_edge("recall", "agent")
    graph.add_conditional_edges("agent", after_agent, {"tools": "tools", "gate": "gate", END: END})
    graph.add_edge("tools", "bookkeep")
    graph.add_edge("bookkeep", "agent")
    graph.add_conditional_edges("gate", lambda s: "agent" if s["status"] == "gate_retry" else END,
                                {"agent": "agent", END: END})
    return graph.compile(checkpointer=checkpointer)
