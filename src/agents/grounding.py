"""Number grounding for the Rédacteur: the model never types a number, code inserts it.

The model writes `{{key:format}}` placeholders; `render_report` replaces each one by the value that a tool
returned. `check_report` refuses a draft that (a) uses a key no tool output provides, (b) uses an unknown
format, or (c) still contains a bare number. Digits that belong to identifiers (run_0001, R1, S3, D9, the
year 2014, list numbering) are allowed.

Fact keys (built from tool outputs, never from the model):
  budget.<label>.<run_id>.<scenario>.<field>   numeric fields of sim_get_budget_account's budget_account
  diag.<label>.<run_id>.<scenario>.<field>     numeric fields of its diagnostics
  run.<label>.<param>                          numeric parameters from sim_list_runs (budget_fraction, share, ...)
  meta.<label>.reportable                      "true" / "false"
  impact.<label>.<scenario>.<indicator>        Person 1's indicators per scenario (ana_compute_metrics, relayed by the orchestrator)
  analysis.<label>.person_basis                text: how the person weighting basis was obtained

KNOWN LIMIT: numbers spelled out in words ("three million") are not detected. The check catches digits.
"""
from __future__ import annotations

import json
import re

from langchain_core.messages import ToolMessage

PLACEHOLDER = re.compile(r"\{\{\s*([A-Za-z0-9_.]+)\s*(?::\s*([a-z0-9]+))?\s*\}\}")
_ALLOWED_IDENTIFIERS = [
    re.compile(r"run_\d+"), re.compile(r"\b[Rr]\d+\b"), re.compile(r"\bS\d\b"), re.compile(r"\bD\d+[a-z]?\b"),
    re.compile(r"\b2014\b"), re.compile(r"(?m)^\s*\d+[.)]\s"),
]
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
FORMATS = {
    "raw": lambda v: repr(round(v, 6)) if isinstance(v, float) else str(v),
    "int": lambda v: str(int(round(v))),
    "f2": lambda v: f"{v:.2f}", "f4": lambda v: f"{v:.4f}",
    "num0": lambda v: f"{v:,.0f}", "num2": lambda v: f"{v:,.2f}",
    "pct1": lambda v: f"{v * 100:.1f}%", "pct2": lambda v: f"{v * 100:.2f}%",
}
DEV_BANNER = ("> **RUN DE DÉVELOPPEMENT : paramètres placeholders (D9-D11 non décidés). "
              "Ces chiffres ne sont pas des résultats et ne doivent pas être cités.**\n\n")


def _content_json(content):
    text = content if isinstance(content, str) else "".join(
        b.get("text", "") if isinstance(b, dict) else str(b) for b in (content if isinstance(content, list) else [content]))
    try:
        return json.loads(text)
    except (ValueError, TypeError):
        return None


def _numeric(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def build_facts(messages) -> dict:
    """Facts from the ToolMessages of a session (errors ignored). Same key scheme as the module docstring."""
    from src.agents.simulateur import parse_registry   # local import: avoids a cycle at import time
    facts: dict = {}
    for m in messages:
        if not isinstance(m, ToolMessage) or m.status == "error":
            continue
        if m.name == "sim_list_runs":
            for e in parse_registry(m.content):
                for k, v in (e.get("params") or {}).items():
                    if _numeric(v):
                        facts[f"run.{e['label']}.{k}"] = v
        elif m.name == "sim_get_budget_account":
            d = _content_json(m.content)
            if not isinstance(d, dict) or "label" not in d:
                continue
            base = f"{d['label']}.{d['run_id']}.{d['scenario_id']}"
            facts[f"meta.{d['label']}.reportable"] = "true" if d.get("reportable") is True else "false"
            for k, v in (d.get("budget_account") or {}).items():
                if _numeric(v):
                    facts[f"budget.{base}.{k}"] = v
            for k, v in (d.get("diagnostics") or {}).items():
                if _numeric(v):
                    facts[f"diag.{base}.{k}"] = v
        elif m.name == "ana_compute_metrics":      # Person 1's analysis, relayed by the orchestrator (run_label added by code)
            d = _content_json(m.content)
            if not isinstance(d, dict) or not d.get("run_label"):
                continue
            label = d["run_label"]
            for sc, metrics in (d.get("summary_by_scenario") or {}).items():
                for k, v in (metrics or {}).items():
                    if _numeric(v):
                        facts[f"impact.{label}.{sc}.{k}"] = v
            facts[f"analysis.{label}.person_basis"] = str(d.get("person_basis", ""))
            status = (d.get("run_status") or {}).get("status")
            if status:
                facts[f"meta.{label}.reportable"] = "true" if status == "reportable" else "false"
    return facts


def check_report(text: str, facts: dict) -> list[str]:
    """Problems that make a draft unacceptable (empty list = grounded)."""
    problems: list[str] = []
    if not facts:
        return ["no tool output to ground the report on: call sim_list_runs / sim_get_budget_account first"]
    for key, fmt in PLACEHOLDER.findall(text):
        if key not in facts:
            near = [k for k in facts if k.split(".")[-1] == key.split(".")[-1]][:4]
            problems.append(f"unknown fact key {key!r}" + (f" (similar keys: {near})" if near else ""))
            continue
        if fmt and fmt not in FORMATS:
            problems.append(f"unknown format {fmt!r} for {key!r}; allowed: {sorted(FORMATS)}")
        elif fmt and fmt != "raw" and not _numeric(facts[key]):
            problems.append(f"format {fmt!r} cannot be applied to the text fact {key!r}")
    rest = PLACEHOLDER.sub(" ", text)
    for rx in _ALLOWED_IDENTIFIERS:
        rest = rx.sub(" ", rest)
    bare = sorted(set(_NUMBER.findall(rest)))
    if bare:
        problems.append(f"bare numbers not allowed (use a {{{{key:format}}}} placeholder): {bare[:8]}")
    return problems


def render_report(text: str, facts: dict) -> str:
    """Replace placeholders by tool values; prepend the dev banner if any run is not reportable."""
    def sub(match):
        key, fmt = match.group(1), match.group(2) or "raw"
        v = facts[key]
        return v if isinstance(v, str) else FORMATS[fmt](v)
    body = PLACEHOLDER.sub(sub, text)
    non_reportable = any(k.endswith(".reportable") and v != "true" for k, v in facts.items())
    return (DEV_BANNER if non_reportable or not any(k.endswith(".reportable") for k in facts) else "") + body
