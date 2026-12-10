from __future__ import annotations

import asyncio
import json
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from api import ROOT
from api.services.session_manager import get_manager
from api.services.results import load_exports, result_label

router = APIRouter(prefix="/api/sessions")


class StartRequest(BaseModel):
    mode: Literal["scripted_demo", "live"] = "scripted_demo"
    run_label: str | None = None
    confirm_live: bool = False
    publish: bool = False


@router.post("")
def start_session(payload: StartRequest):
    manager = get_manager(ROOT)
    try:
        run_label = payload.run_label
        if not run_label:
            try:
                _, exports = load_exports(ROOT)
                run_label = result_label(ROOT, exports)
            except (OSError, FileNotFoundError):
                run_label = None
        return manager.start(payload.mode, run_label, payload.confirm_live, payload.publish)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{session_id}/events")
async def session_events(session_id: str, request: Request):
    manager = get_manager(ROOT)
    state = manager.get(session_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Session inconnue.")
    try:
        last_id = int(request.headers.get("last-event-id", "0"))
    except ValueError:
        last_id = 0

    async def stream():
        cursor = last_id
        while True:
            if await request.is_disconnected():
                break
            current = manager.get(session_id)
            if current is None:
                break
            events = current["events"]
            for event in events[cursor:]:
                cursor = int(event["seq"])
                yield f"id: {cursor}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            if current["status"] != "running" and cursor >= len(events):
                yield "event: close\ndata: {}\n\n"
                break
            await asyncio.sleep(0.25)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.post("/{session_id}/cancel")
def cancel_session(session_id: str):
    if not get_manager(ROOT).cancel(session_id):
        raise HTTPException(status_code=404, detail="Session active introuvable.")
    return {"id": session_id, "status": "cancelled"}


class ApprovalRequest(BaseModel):
    decision: Literal["approve", "deny"]


@router.post("/{session_id}/approvals/{approval_id}")
def decide_approval(session_id: str, approval_id: str, payload: ApprovalRequest):
    if not get_manager(ROOT).decide(session_id, approval_id, payload.decision):
        raise HTTPException(status_code=404, detail="Demande d'approbation introuvable ou déjà traitée.")
    return {"approval_id": approval_id, "decision": payload.decision}
