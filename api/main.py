"""Thin local API and static app server. Research calculations stay in src.dashboard.data."""
from __future__ import annotations

import os
import sys
import json
import datetime as dt
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from api import ROOT
from api.routers.project import router as project_router
from api.routers.results import router as results_router
from api.routers.sessions import router as sessions_router
from src.orchestration.models import model_names

app = FastAPI(title="Projet 49 · Transferts monétaires · Maroc", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)
app.include_router(results_router)
app.include_router(project_router)
app.include_router(sessions_router)


def _key_present() -> bool:
    """Check key presence server-side without exposing or logging its value."""
    if os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY"):
        return True
    env_path = ROOT / ".env"
    if not env_path.is_file():
        return False
    try:
        values = dotenv_values(env_path)
        return bool(values.get("GEMINI_API_KEY") or values.get("GOOGLE_API_KEY"))
    except (OSError, UnicodeError, ValueError):
        return False


def _availability() -> dict[str, bool]:
    return {
        "results": (ROOT / "analyse_population" / "resultats" / "scenario_metrics.csv").is_file(),
        "groups": (ROOT / "analyse_population" / "resultats" / "group_impacts.csv").is_file(),
        "parameters": all((ROOT / "configs" / f"{name}.yaml").is_file()
                          for name in ("scenarios", "shocks", "consumption")),
        "run_registry": (ROOT / "outputs" / "runs" / "registry.jsonl").is_file(),
        "orchestration_outputs": (ROOT / "outputs" / "orchestration").is_dir(),
    }


def _last_quota_event() -> dict | None:
    base = ROOT / "outputs" / "orchestration"
    events = []
    if not base.is_dir():
        return None
    for path in base.glob("*/*events_*.jsonl"):
        try:
            lines = path.read_bytes()[-262144:].decode("utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("event") == "quota_error":
                events.append(row)
    if not events:
        return None
    latest = max(events, key=lambda row: str(row.get("ts", "")))
    wait = latest.get("retry_after_s")
    reset = None
    if isinstance(wait, (int, float)):
        reset = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=max(0, wait))).isoformat().replace("+00:00", "Z")
    return {"seen_at": latest.get("ts"), "model": latest.get("model"), "bucket": latest.get("bucket"),
            "retry_after_s": wait, "reset_at": reset}


@app.get("/api/health")
def health() -> dict:
    """Return safe runtime diagnostics; never include environment or file contents."""
    return {
        "status": "ok",
        "python_version": ".".join(map(str, sys.version_info[:3])),
        "api_version": app.version,
        "key_present": _key_present(),
        "models": model_names(),
        "data_availability": _availability(),
        "last_429": _last_quota_event(),
    }


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    index_file = ROOT / "web" / "dist" / "index.html"
    if not index_file.is_file():
        from fastapi import HTTPException

        raise HTTPException(status_code=503, detail="Interface web non construite. Lancez npm run build dans web/.")
    return FileResponse(index_file)


@app.get("/{path:path}", include_in_schema=False)
def frontend_asset(path: str) -> FileResponse:
    """Serve built assets and let the client router handle page URLs."""
    from fastapi import HTTPException

    dist = (ROOT / "web" / "dist").resolve()
    index_file = dist / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="Interface web non construite.")
    candidate = (dist / path).resolve()
    if candidate != dist and dist not in candidate.parents:
        raise HTTPException(status_code=404, detail="Fichier introuvable.")
    if candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(index_file)
