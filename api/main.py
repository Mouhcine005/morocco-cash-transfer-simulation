"""Thin local API and static app server. Research calculations stay in src.dashboard.data."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import dotenv_values
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from src.orchestration.models import model_names

ROOT = Path(__file__).resolve().parents[1]
app = FastAPI(title="Projet 49 · Transferts monétaires · Maroc", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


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
