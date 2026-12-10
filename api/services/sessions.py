from __future__ import annotations

import json
import re
from pathlib import Path


def _fixture(root: Path, name: str) -> Path:
    return Path(root) / "web" / "fixtures" / name


def _fixture_events(content: str) -> list[dict]:
    """Normalize facts preserved in the legacy transcript; omitted timing stays omitted."""
    events: list[dict] = []

    def add(name: str, **fields) -> None:
        events.append({"seq": len(events) + 1, "event": name, **fields})

    header = re.search(r"(?m)^# Session d'orchestration · run (\S+) · (\S+)$", content)
    if header:
        add("session_start", ts=header.group(2), run_label=header.group(1), mode="scripted_demo")

    decision_block = re.search(r"(?ms)^## Décisions du superviseur\s*\n(.*?)(?=^## |\Z)", content)
    if decision_block:
        for line in decision_block.group(1).splitlines():
            match = re.match(r"\s*\d+\.\s+(.*)", line)
            if not match:
                continue
            statement = match.group(1)
            refused = statement.startswith("choix refusé :")
            if refused:
                choice = re.search(r"'([^']+)'", statement)
                add("supervisor_decision", status="refused", choice=choice.group(1) if choice else None,
                    reason=statement)
            else:
                choice, separator, reason = statement.partition(": ")
                add("supervisor_decision", choice=choice if separator else statement,
                    reason=reason if separator else "")

    agent_blocks = re.finditer(r"(?ms)^## (generateur|simulateur|analyste|redacteur)\s*\n(.*?)(?=^## |\Z)", content)
    for block in agent_blocks:
        agent, body = block.groups()
        add("agent_start", agent=agent)
        lines = body.splitlines()
        index = 0
        while index < len(lines):
            call = re.search(r"→ appelle ([\w]+)\((.*)\)", lines[index])
            if not call:
                index += 1
                continue
            tool, raw_args = call.groups()
            args = {"recorded_args": raw_args} if raw_args else {}
            add("tool_start", agent=agent, tool=tool, args=args)
            result_line = lines[index + 1] if index + 1 < len(lines) else ""
            result = re.search(r"←\s*[^:]+\s*:\s*([✓•])\s*(.*)", result_line)
            if result:
                add("tool_end", agent=agent, tool=tool, ok=result.group(1) == "✓",
                    result_preview=result.group(2))
                index += 1
            index += 1
        add("agent_end", agent=agent, status="ok")

    handoff_block = re.search(r"(?ms)^## Messages entre agents \(D18\)\s*\n(.*?)(?=^## |\Z)", content)
    if handoff_block:
        for line in handoff_block.group(1).splitlines():
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if len(cells) == 6 and cells[0] != "agent" and not set("-:").issuperset(cells[0]):
                add("handoff", agent=cells[0], status=cells[1], run_label=cells[2],
                    population_variant=cells[3], reportable=cells[4], note=cells[5])

    status = re.search(r"(?im)^##\s*Statut final\s*:\s*([a-z_]+)", content)
    add("session_end", status=status.group(1) if status else "incomplete")
    return events


def _read_events(path: Path) -> tuple[list[dict], int]:
    events, corrupt = [], 0
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return [], 1
    for line in lines:
        try:
            event = json.loads(line)
            if isinstance(event, dict):
                events.append(event)
        except json.JSONDecodeError:
            corrupt += 1
    return events, corrupt


def list_sessions(root: Path) -> list[dict]:
    base = root / "outputs" / "orchestration"
    sessions: dict[str, dict] = {}
    event_dirs = set()
    for event_file in base.glob("*/*events_*.jsonl"):
        event_dirs.add(event_file.parent)
        events, corrupt = _read_events(event_file)
        if not events:
            continue
        session_id = str(events[0].get("session_id") or event_file.stem)
        start = next((event for event in events if event.get("event") == "session_start"), {})
        end = next((event for event in reversed(events) if event.get("event") == "session_end"), {})
        sessions[session_id] = {"id": session_id, "run_label": start.get("run_label", event_file.parent.name),
                                "mode": start.get("mode", "unknown"), "status": end.get("status", "running" if not end else "incomplete"),
                                "event_count": len(events), "journal_partiel": False, "corrupt_lines": corrupt,
                                "updated": events[-1].get("ts")}
    for log in base.glob("*/session_*.md"):
        if log.parent in event_dirs:
            continue
        session_id = f"partial:{log.parent.name}:{log.stem}"
        try:
            content = log.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            content = ""
        mode = "scripted_demo" if "MODÈLE SCRIPTÉ" in content.upper() else (
            "live" if re.search(r"(?im)^Modèles\s*:", content) else "unknown")
        status_match = re.search(r"(?im)^##\s*Statut final\s*:\s*([a-z_]+)", content)
        status = status_match.group(1) if status_match else (
            "stopped_model_error" if re.search(r"\b429\b|RESOURCE_EXHAUSTED|aucune réponse en 90s", content, re.I)
            else "incomplete")
        sessions[session_id] = {"id": session_id, "run_label": log.parent.name, "mode": mode,
                                "status": "journal partiel", "recorded_status": status, "event_count": 0, "journal_partiel": True,
                                "log_path": str(log.relative_to(root)), "updated": log.stat().st_mtime}
    fixture = _fixture(root, "scripted_demo_session.md")
    fixture_id = "fixture:scripted_demo"
    if fixture.is_file() and fixture_id not in sessions:
        content = fixture.read_text(encoding="utf-8")
        status_match = re.search(r"(?im)^##\s*Statut final\s*:\s*([a-z_]+)", content)
        fixture_events = _fixture_events(content)
        sessions[fixture_id] = {"id": fixture_id, "run_label": "run_0005", "mode": "scripted_demo",
                                "status": "journal partiel", "recorded_status": status_match.group(1) if status_match else "complete",
                                "event_count": len(fixture_events), "journal_partiel": True, "log_path": "web/fixtures/scripted_demo_session.md",
                                "updated": fixture.stat().st_mtime}
    return sorted(sessions.values(), key=lambda row: str(row.get("updated", "")), reverse=True)


def get_session(root: Path, session_id: str) -> dict | None:
    if session_id == "fixture:scripted_demo":
        fixture = _fixture(root, "scripted_demo_session.md")
        if fixture.is_file():
            content = fixture.read_text(encoding="utf-8")
            return {"id": session_id, "events": _fixture_events(content), "log": content, "journal_partiel": True}
        return None
    if session_id.startswith("partial:"):
        parts = session_id.split(":", 2)
        if len(parts) != 3:
            return None
        candidate = (root / "outputs" / "orchestration" / parts[1] / f"{parts[2]}.md").resolve()
        allowed = (root / "outputs" / "orchestration").resolve()
        if allowed not in candidate.parents or not candidate.is_file():
            return None
        return {"id": session_id, "events": [], "log": candidate.read_text(encoding="utf-8"), "journal_partiel": True}
    for path in (root / "outputs" / "orchestration").glob("*/*events_*.jsonl"):
        events, corrupt = _read_events(path)
        if events and str(events[0].get("session_id")) == session_id:
            return {"id": session_id, "events": events, "corrupt_lines": corrupt, "journal_partiel": False}
    return None
