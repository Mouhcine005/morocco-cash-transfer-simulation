"""Hand-off messages between agents (decision D18) and the shared memory of the orchestrator.

A hand-off is a small JSON object that one agent leaves for the next one. It is built by CODE from tool
outputs (never written by a model), so the next agent can trust the paths, hashes and status it carries.

    {"from": "simulateur", "status": "ok" | "failed" | "refused", "run_label": "run_0005",
     "results_path": ..., "metadata_path": ..., "population_variant": "base", "population_sha256": ...,
     "reportable": true, "note": "...", "at": "<UTC time>"}

MEMORY: every hand-off is appended to outputs/orchestration/memory.jsonl (override with ORCH_MEMORY).
The supervisor reads the last entries at the start of a session, so a new session knows what earlier ones did.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

DEFAULT_MEMORY = Path("outputs/orchestration/memory.jsonl")


def memory_path() -> Path:
    return Path(os.environ.get("ORCH_MEMORY", DEFAULT_MEMORY))


def make_handoff(sender: str, status: str, *, run_label: str | None = None, results_path: str | None = None,
                 metadata_path: str | None = None, population_variant: str | None = None,
                 population_sha256: str | None = None, reportable: bool | None = None, note: str = "") -> dict:
    return {"from": sender, "status": status, "run_label": run_label, "results_path": results_path,
            "metadata_path": metadata_path, "population_variant": population_variant,
            "population_sha256": population_sha256, "reportable": reportable, "note": note,
            "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}


def append_memory(handoff: dict, path: Path | None = None) -> None:
    p = path or memory_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(handoff, ensure_ascii=False) + "\n")


def read_memory(limit: int = 8, path: Path | None = None) -> list[dict]:
    p = path or memory_path()
    if not p.exists():
        return []
    rows = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return rows[-limit:]


def summarize_memory(limit: int = 8, path: Path | None = None) -> str:
    rows = read_memory(limit, path)
    if not rows:
        return "MEMORY (earlier sessions): empty."
    lines = [f"- {r.get('at', '?')} {r.get('from')} -> {r.get('status')} run={r.get('run_label')} "
             f"variant={r.get('population_variant')} {r.get('note', '')}".rstrip() for r in rows]
    return (f"MEMORY (earlier sessions, last {len(rows)} hand-offs; context only, the state of the current "
            "session takes priority):\n" + "\n".join(lines))
