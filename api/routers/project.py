from __future__ import annotations

import json
import re
import datetime as dt
import hashlib
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from api import ROOT
from src.dashboard import data as dashboard_data
from api.services import sessions as session_service
from api.services.session_manager import get_manager

router = APIRouter(prefix="/api")
DOC_ROOTS = (ROOT / "docs", ROOT / "contracts", ROOT / "analyse_population" / "docs")
SLUG = re.compile(r"^[a-zA-Z0-9_-]+$")


def _reports():
    reports = dashboard_data.list_reports(ROOT)
    if reports:
        return reports
    fixture = ROOT / "web" / "fixtures" / "report_run_0005.md"
    return [("run_0005-demo", fixture)] if fixture.is_file() else []


class ArchiveRequest(BaseModel):
    confirm: bool = False


@router.get("/docs")
def list_docs():
    entries = []
    for folder in DOC_ROOTS:
        if folder.is_dir():
            for path in folder.glob("*.md"):
                entries.append({"slug": f"{folder.name}-{path.stem}", "title": path.stem.replace("_", " "),
                               "group": folder.name, "path": str(path.relative_to(ROOT))})
    return {"docs": sorted(entries, key=lambda item: (item["group"], item["title"].lower()))}


@router.get("/docs/{slug}")
def get_doc(slug: str):
    if not SLUG.fullmatch(slug):
        raise HTTPException(status_code=404, detail="Document introuvable.")
    for folder in DOC_ROOTS:
        prefix = f"{folder.name}-"
        if slug.startswith(prefix):
            name = slug[len(prefix):]
            path = (folder / f"{name}.md").resolve()
            if folder.resolve() in path.parents and path.is_file():
                return {"slug": slug, "title": name.replace("_", " "), "content": path.read_text(encoding="utf-8")}
    raise HTTPException(status_code=404, detail="Document introuvable.")


@router.get("/reports")
def list_reports():
    reports = []
    for label, path in _reports():
        reports.append({"label": label, "modified": path.stat().st_mtime, "path": str(path.relative_to(ROOT))})
    return {"reports": reports}


@router.get("/reports/{label}")
def get_report(label: str):
    if not SLUG.fullmatch(label):
        raise HTTPException(status_code=404, detail="Rapport introuvable.")
    report = next((path for name, path in _reports() if name == label), None)
    if report is None:
        raise HTTPException(status_code=404, detail="Rapport introuvable.")
    return {"label": label, "content": report.read_text(encoding="utf-8")}


@router.get("/handoffs")
def handoffs(limit: int = Query(60, ge=1, le=500)):
    frame = dashboard_data.read_handoffs(ROOT, limit)
    partial = False
    if frame.empty:
        partial = True
        fixture = ROOT / "web" / "fixtures" / "memory_sample.jsonl"
        rows = []
        if fixture.is_file():
            for line in fixture.read_text(encoding="utf-8").splitlines():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        if rows:
            import pandas as pd
            frame = pd.DataFrame(rows[-limit:])
    from api.services.results import clean
    return {"rows": clean(frame.to_dict(orient="records")), "partial": partial}


@router.post("/memory/archive")
def archive_memory(payload: ArchiveRequest):
    if not payload.confirm:
        raise HTTPException(status_code=409, detail="Une confirmation explicite est requise.")
    source = ROOT / "outputs" / "orchestration" / "memory.jsonl"
    if not source.is_file():
        raise HTTPException(status_code=404, detail="Aucun fichier mémoire à archiver.")
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    destination = source.with_name(f"memory_{stamp}.jsonl")
    source.replace(destination)
    return {"archived": str(destination.relative_to(ROOT))}


@router.get("/runs")
def runs():
    path = ROOT / "outputs" / "runs" / "registry.jsonl"
    entries = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return {"runs": entries, "registry_available": path.is_file()}


@router.get("/runs/{label}")
def run_detail(label: str):
    if not SLUG.fullmatch(label):
        raise HTTPException(status_code=404, detail="Run introuvable.")
    path = ROOT / "outputs" / "runs" / "registry.jsonl"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Registre indisponible.")
    entry = None
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("label") == label:
            entry = row
    if entry is None:
        raise HTTPException(status_code=404, detail="Run introuvable.")
    metadata = None
    rel = entry.get("metadata_path")
    if rel:
        candidate = (ROOT / rel).resolve()
        if ROOT.resolve() in candidate.parents and candidate.is_file():
            try:
                metadata = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                metadata = None
    manifest = ROOT / "docs" / "final_runs.md"
    return {"run": entry, "metadata": metadata,
            "manifest": manifest.read_text(encoding="utf-8") if manifest.is_file() else None,
            "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest() if manifest.is_file() else None}


@router.get("/meta/scenarios")
def scenario_metadata():
    params = dashboard_data.load_parameters(ROOT)
    return {"scenarios": params.get("scenarios") or {},
            "source_file": "configs/scenarios.yaml"}


@router.get("/parameters")
def parameters():
    values = dashboard_data.load_parameters(ROOT)
    return {"parameters": values, "rows": dashboard_data.parameters_rows(values)}


@router.get("/decisions")
def decisions():
    files = [ROOT / "docs" / name for name in ("pending_decisions.md", "methodology.md")]
    decisions_by_id = {}
    for path in files:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        for match in re.finditer(r"(?im)^.*\b(D\d+[a-z]?)\b.*$", text):
            line = match.group(0).strip()
            key = match.group(1).upper()
            lower = line.lower()
            status = "approved" if any(word in lower for word in ("approuvé", "approved", "acté")) else "pending"
            decisions_by_id[key] = {"id": key, "status": status, "text": line, "source_file": str(path.relative_to(ROOT))}
    return {"decisions": sorted(decisions_by_id.values(), key=lambda row: (int(re.search(r"\d+", row["id"]).group()), row["id"]))}


@router.get("/final-runs")
def final_runs():
    path = ROOT / "docs" / "final_runs.md"
    if not path.is_file():
        return {"content": None, "sha256": None}
    raw = path.read_bytes()
    return {"content": raw.decode("utf-8", errors="replace"), "sha256": hashlib.sha256(raw).hexdigest(),
            "source_file": str(path.relative_to(ROOT))}


@router.get("/integrity/verify")
def verify_integrity():
    sums = ROOT / "SHA256SUMS.txt"
    if not sums.is_file():
        return {"available": False, "verified": [], "missing": [], "mismatched": [],
                "message": "SHA256SUMS.txt est absent; aucune empreinte n'a été recalculée."}
    verified, missing, mismatched = [], [], []
    for line in sums.read_text(encoding="utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+[* ]?(.+)", line.strip())
        if not match:
            continue
        expected, rel = match.groups()
        candidate = (ROOT / rel).resolve()
        if ROOT.resolve() not in candidate.parents or not candidate.is_file():
            missing.append(rel)
        elif candidate.stat().st_size > 5_000_000:
            continue
        elif hashlib.sha256(candidate.read_bytes()).hexdigest().lower() == expected.lower():
            verified.append(rel)
        else:
            mismatched.append(rel)
    return {"available": True, "verified": verified, "missing": missing, "mismatched": mismatched}


@router.get("/tools")
def tools():
    catalog = [
        {"server": "simulation", "tools": [
            {"name": "sim_list_runs", "agent": "simulateur", "write": False, "description": "Liste les runs enregistrés et leurs paramètres."},
            {"name": "sim_validate_output", "agent": "simulateur", "write": False, "description": "Vérifie la structure et les contrôles d'un export de simulation."},
            {"name": "sim_get_budget_account", "agent": "simulateur", "write": False, "description": "Lit le compte budgétaire validé d'un scénario."},
            {"name": "sim_run_scenario", "agent": "simulateur", "write": True, "description": "Exécute une simulation quand le superviseur l'autorise."},
        ]},
        {"server": "population", "tools": [
            {"name": name, "agent": "generateur", "write": name == "pop_build_population",
             "description": "Inspecte les microdonnées ou construit/vérifie la population."}
            for name in ("pop_list_raw_files", "pop_inspect_data", "pop_compare_rgph", "pop_build_population")
        ]},
        {"server": "analysis", "tools": [
            {"name": name, "agent": "analyste", "write": name == "ana_publish_metrics",
             "description": "Contrôle la population, lit les métadonnées, calcule les métriques ou publie avec approbation."}
            for name in ("ana_check_population", "ana_check_simulation", "ana_read_run_metadata",
                         "ana_compute_metrics", "ana_publish_metrics", "ana_read_decisions")
        ]},
    ]
    usage: dict[str, dict] = {}
    base = ROOT / "outputs" / "orchestration"
    if base.is_dir():
        for path in base.glob("*/*events_*.jsonl"):
            for event in session_service._read_events(path)[0]:
                if event.get("event") not in {"tool_start", "tool_end"} or not event.get("tool"):
                    continue
                stats = usage.setdefault(str(event["tool"]), {"calls": 0, "successes": 0, "durations": []})
                if event["event"] == "tool_start":
                    stats["calls"] += 1
                else:
                    stats["successes"] += bool(event.get("ok"))
                    if isinstance(event.get("duration_ms"), (int, float)):
                        stats["durations"].append(event["duration_ms"])
    for server in catalog:
        for item in server["tools"]:
            stats = usage.get(item["name"], {"calls": 0, "successes": 0, "durations": []})
            item["calls"] = stats["calls"]
            item["success_rate"] = round(stats["successes"] / len(stats["durations"]), 3) if stats["durations"] else None
            item["mean_duration_ms"] = round(sum(stats["durations"]) / len(stats["durations"])) if stats["durations"] else None
    return {"servers": catalog}


@router.get("/sessions")
def sessions():
    recorded = session_service.list_sessions(ROOT)
    live_ids = {row["id"] for row in get_manager(ROOT).list()}
    return {"sessions": get_manager(ROOT).list() + [row for row in recorded if row["id"] not in live_ids]}


@router.get("/sessions/{session_id}")
def session(session_id: str):
    running = get_manager(ROOT).get(session_id)
    if running:
        return running
    item = session_service.get_session(ROOT, session_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Session introuvable.")
    return item
