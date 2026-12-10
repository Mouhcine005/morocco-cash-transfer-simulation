"""Append-only JSONL observer for orchestration sessions; callbacks never alter graph behavior."""
from __future__ import annotations

import datetime as dt
import json
import re
import threading
import time
import uuid
from pathlib import Path

from langchain_core.callbacks import BaseCallbackHandler


class EventSink(BaseCallbackHandler):
    def __init__(self, run_label: str, root: Path, *, session_id: str | None = None):
        self.session_id = session_id or str(uuid.uuid4())
        self.root = Path(root)
        self.directory = self.root / "outputs" / "orchestration" / run_label
        self.directory.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.path = self.directory / f"events_{session_id or stamp}.jsonl"
        self.seq = 0
        self._lock = threading.Lock()
        self._started: dict[str, float] = {}
        self._llm_models: dict[str, tuple[str | None, str | None]] = {}
        self._tool_info: dict[str, tuple[str | None, str]] = {}

    @staticmethod
    def _agent(metadata: dict | None, serialized: dict | None = None) -> str | None:
        meta = metadata or {}
        name = meta.get("langgraph_node") or meta.get("agent") or (serialized or {}).get("name")
        known = {"supervisor", "generateur", "simulateur", "analyste", "redacteur"}
        return str(name) if name in known else None

    @staticmethod
    def _now() -> str:
        return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _safe(value, key: str = ""):
        if "token" in key.lower():
            return "[REDACTED]" if value else value
        if isinstance(value, dict):
            return {str(k): EventSink._safe(v, str(k)) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [EventSink._safe(item) for item in value]
        if isinstance(value, str):
            return re.sub(r'("confirmation_token"\s*:\s*)"(?:\\.|[^"\\])*"', r'\1"[REDACTED]"', value)
        return value

    def emit(self, event: str, **fields) -> dict:
        with self._lock:
            self.seq += 1
            row = {"ts": self._now(), "session_id": self.session_id, "seq": self.seq, "event": event, **self._safe(fields)}
            with self.path.open("a", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            return row

    def on_chain_start(self, serialized, inputs, *, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        agent = self._agent(metadata, serialized)
        if agent and agent != "supervisor":
            self._started[str(run_id)] = time.perf_counter()
            self.emit("agent_start", agent=agent, model=(metadata or {}).get("ls_model_name"))

    def on_chain_end(self, outputs, *, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        agent = self._agent(metadata)
        started = self._started.pop(str(run_id), None)
        if agent and agent != "supervisor":
            self.emit("agent_end", agent=agent, status="ok",
                      duration_ms=round((time.perf_counter() - started) * 1000) if started else 0)

    def on_tool_start(self, serialized, input_str, *, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        self._started[f"tool:{run_id}"] = time.perf_counter()
        tool_name = (serialized or {}).get("name", "outil")
        agent = self._agent(metadata)
        self._tool_info[str(run_id)] = (agent, tool_name)
        safe_input = re.sub(r'("confirmation_token"\s*:\s*)"(?:\\.|[^"\\])*"', r'\1"[REDACTED]"', str(input_str))
        self.emit("tool_start", agent=agent, tool=tool_name, args=safe_input[:2000])

    def on_tool_end(self, output, *, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        started = self._started.pop(f"tool:{run_id}", None)
        agent, tool = self._tool_info.pop(str(run_id), (self._agent(metadata), "outil"))
        self.emit("tool_end", agent=agent, tool=tool, ok=True,
                  duration_ms=round((time.perf_counter() - started) * 1000) if started else 0,
                  result_preview=str(output)[:1000])

    def on_tool_error(self, error, *, run_id, parent_run_id=None, **kwargs):
        started = self._started.pop(f"tool:{run_id}", None)
        agent, tool = self._tool_info.pop(str(run_id), (None, "outil"))
        self.emit("tool_end", agent=agent, tool=tool, ok=False, duration_ms=round((time.perf_counter() - started) * 1000) if started else 0,
                  result_preview=f"{type(error).__name__}: {error}"[:1000])

    def on_llm_end(self, response, *, run_id, parent_run_id=None, **kwargs):
        started = self._started.pop(f"llm:{run_id}", None)
        agent, model = self._llm_models.pop(str(run_id), (None, None))
        self.emit("llm_call", agent=agent, model=model, ok=True,
                  duration_ms=round((time.perf_counter() - started) * 1000) if started else 0)

    def on_llm_error(self, error, *, run_id, parent_run_id=None, **kwargs):
        started = self._started.pop(f"llm:{run_id}", None)
        message = str(error)
        agent, model = self._llm_models.pop(str(run_id), (None, None))
        self.emit("llm_call", agent=agent, model=model, ok=False,
                  duration_ms=round((time.perf_counter() - started) * 1000) if started else 0,
                  error_kind=type(error).__name__)
        if re.search(r"429|RESOURCE_EXHAUSTED", message, re.I):
            wait = re.search(r"retry(?:\s+after|Delay)?[^0-9]{0,16}(\d+(?:\.\d+)?)\s*s", message, re.I)
            self.emit("quota_error", model=None, bucket=None,
                      retry_after_s=float(wait.group(1)) if wait else None)

    def on_chat_model_start(self, serialized, messages, *, run_id, parent_run_id=None, tags=None, metadata=None, **kwargs):
        model = (metadata or {}).get("ls_model_name")
        self._started[f"llm:{run_id}"] = time.perf_counter()
        self._llm_models[str(run_id)] = (self._agent(metadata), model)
        self.emit("llm_start", agent=self._agent(metadata), model=model)
