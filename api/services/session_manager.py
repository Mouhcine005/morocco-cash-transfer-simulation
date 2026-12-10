from __future__ import annotations

import json
import os
import re
import datetime as dt
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path


class SessionManager:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._lock = threading.RLock()
        self._sessions: dict[str, dict] = {}

    def start(self, mode: str, run_label: str | None, confirm_live: bool, publish: bool = False) -> dict:
        if mode not in {"scripted_demo", "live"}:
            raise ValueError("mode doit être scripted_demo ou live")
        if mode == "live" and not confirm_live:
            raise PermissionError("Le lancement live exige une confirmation explicite.")
        if run_label and not re.fullmatch(r"run_\d{4}", run_label):
            raise ValueError("run_label invalide")
        with self._lock:
            if mode == "live" and any(s["mode"] == "live" and s["status"] == "running" for s in self._sessions.values()):
                raise RuntimeError("Une session live est déjà en cours.")
            session_id = str(uuid.uuid4())
            command = [sys.executable, "-m", "src.orchestration.run"]
            command += ["--session-id", session_id]
            approval_dir = self.root / "outputs" / "orchestration" / (run_label or "pending") / "approvals" / session_id
            if mode == "scripted_demo":
                command.append("--scripted-demo")
            command += ["--approve", "web", "--approval-dir", str(approval_dir)]
            if publish:
                command.append("--publish")
            if run_label:
                command += ["--run-label", run_label]
            process = subprocess.Popen(command, cwd=self.root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace", bufsize=1)
            state = {"id": session_id, "mode": mode, "run_label": run_label, "status": "running",
                     "started": time.time(), "events": [], "process": process, "approval_dir": approval_dir,
                     "publish": publish, "event_file": self.root / "outputs" / "orchestration" / (run_label or "pending") / f"events_{session_id}.jsonl"}
            self._sessions[session_id] = state
            threading.Thread(target=self._read_output, args=(session_id,), daemon=True).start()
            return self._public(state)

    def _public(self, state: dict) -> dict:
        return {key: state[key] for key in ("id", "mode", "run_label", "status", "started")} | {
            "event_count": len(state["events"]), "journal_partiel": False,
        }

    def _read_output(self, session_id: str) -> None:
        with self._lock:
            state = self._sessions[session_id]
            process = state["process"]
        for line in process.stdout or ():
            with self._lock:
                events = state["events"]
                events.append({"ts": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"), "event": "log", "text": line.rstrip("\r\n"),
                               "level": "error" if "Traceback" in line or "ERROR" in line else "info"})
        code = process.wait()
        with self._lock:
            if state["status"] != "cancelled":
                state["status"] = "complete" if code == 0 else "incomplete"

    def get(self, session_id: str) -> dict | None:
        with self._lock:
            state = self._sessions.get(session_id)
            if state is None:
                return None
            pending = []
            for path in state["approval_dir"].glob("*.request.json"):
                try:
                    pending.append(json.loads(path.read_text(encoding="utf-8")))
                except (OSError, json.JSONDecodeError):
                    continue
            structured = []
            try:
                for line in state["event_file"].read_text(encoding="utf-8").splitlines():
                    try:
                        row = json.loads(line)
                        if isinstance(row, dict):
                            structured.append(row)
                    except json.JSONDecodeError:
                        continue
            except (OSError, UnicodeError):
                pass
            events = sorted([*structured, *state["events"]], key=lambda event: str(event.get("ts", "")))
            for index, event in enumerate(events, 1):
                event.setdefault("source_seq", event.get("seq"))
                event["seq"] = index
            return {**self._public(state), "event_count": len(events), "events": events, "pending_approvals": pending}

    def decide(self, session_id: str, approval_id: str, decision: str) -> bool:
        if decision not in {"approve", "deny"}:
            raise ValueError("decision doit être approve ou deny")
        with self._lock:
            state = self._sessions.get(session_id)
            if not state:
                return False
            request = state["approval_dir"] / f"{approval_id}.request.json"
            response = state["approval_dir"] / f"{approval_id}.response.json"
            if not request.is_file() or response.exists():
                return False
            try:
                payload = json.loads(request.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return False
            if payload.get("approval_id") != approval_id:
                return False
            response.parent.mkdir(parents=True, exist_ok=True)
            response.write_text(json.dumps({"approval_id": approval_id, "decision": decision}), encoding="utf-8")
            return True

    def list(self) -> list[dict]:
        with self._lock:
            return sorted((self._public(state) for state in self._sessions.values()),
                          key=lambda row: row["started"], reverse=True)

    def cancel(self, session_id: str) -> bool:
        with self._lock:
            state = self._sessions.get(session_id)
            if not state or state["status"] != "running":
                return False
            process = state["process"]
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        else:
            process.terminate()
        with self._lock:
            state["status"] = "cancelled"
            events = state["events"]
            events.append({"ts": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
                           "event": "session_end", "status": "cancelled"})
        return True


manager: SessionManager | None = None


def get_manager(root: Path) -> SessionManager:
    global manager
    if manager is None or manager.root != root:
        manager = SessionManager(root)
    return manager
