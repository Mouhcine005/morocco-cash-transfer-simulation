"""Readable trace of what an agent did (tool calls and results), built from its messages.

Used by the CLI (live display) and by the session log. Only what really happened is shown: the calls the model made
and the results the tools returned, shortened. Nothing here is written by a model.
"""
from __future__ import annotations

import json

from langchain_core.messages import AIMessage, ToolMessage


def short(value, n: int = 100) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


def _args(args: dict) -> str:
    return ", ".join(f"{k}={short(v, 30)}" for k, v in (args or {}).items())


def _text(content) -> str:
    """Tool content as plain text (MCP tools may return a list of content blocks)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


def _result(msg: ToolMessage) -> str:
    text = _text(msg.content)
    if msg.status == "error" or text.startswith("ERREUR"):
        return "✗ " + short(text, 110)
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return "· " + short(text, 110)
    if isinstance(data, list):
        return f"✓ {len(data)} éléments"
    if not isinstance(data, dict):
        return "· " + short(text, 110)
    if msg.name == "ana_compute_metrics" and data.get("ok"):
        n = sum(1 for k in (data.get("summary_by_scenario") or {}) if str(k).startswith("S"))
        return f"✓ indicateurs de {n} scénarios, base personne : {data.get('person_basis')}"
    if msg.name == "sim_get_budget_account" and isinstance(data.get("budget_account"), dict):
        used = data["budget_account"].get("budget_utilization")
        return (f"✓ compte budgétaire {data.get('scenario_id')} (réplication {data.get('run_id')}) lu"
                + (f" : utilisation du budget {used:.4f}" if isinstance(used, (int, float)) else ""))
    if msg.name == "pop_build_population" and isinstance(data.get("preview"), dict):
        same = data["preview"].get("identical_to_existing_population_csv")
        return f"✓ aperçu validé en mémoire, identique au fichier existant : {same} (rien écrit)"
    if msg.name == "sim_validate_output":
        return f"{'✓' if data.get('passed') else '✗'} validation du run : {data.get('passed')}"
    flag = "✓" if data.get("ok") or data.get("passed") else "•"
    bits = [f"{k}={short(data[k], 60)}" for k in ("status", "error", "message") if data.get(k)]
    return f"{flag} " + (", ".join(bits) if bits else "ok" if flag == "✓" else short(data, 80))


def agent_lines(messages) -> list[str]:
    """One line per tool call, per tool result and for the final answer, in order."""
    lines: list[str] = []
    for m in messages:
        if isinstance(m, AIMessage):
            calls = getattr(m, "tool_calls", None) or []
            for tc in calls:
                lines.append(f"  → appelle {tc['name']}({_args(tc.get('args'))})")
            if not calls and m.content:
                text = m.content if isinstance(m.content, str) else str(m.content)
                lines.append("  ✎ " + short(text, 200))
        elif isinstance(m, ToolMessage):
            lines.append(f"  ← {m.name} : {_result(m)}")
    return lines
