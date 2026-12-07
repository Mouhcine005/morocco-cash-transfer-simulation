"""One model per agent, so the daily request quota of a model bucket is not shared by the whole session.

Environment (PowerShell or .env):
    GEMINI_MODEL                 default model (as before)
    GEMINI_MODEL_SUPERVISOR      optional, model of the supervisor
    GEMINI_MODEL_SIMULATEUR      optional
    GEMINI_MODEL_ANALYSTE        optional
    GEMINI_MODEL_REDACTEUR       optional
An agent without its own variable uses GEMINI_MODEL. The adapter in src/agents/llm.py (timeouts, retries) is
reused unchanged: it is called once per distinct model, with GEMINI_MODEL set to that model during the call.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

AGENT_NAMES = ("supervisor", "simulateur", "analyste", "redacteur")


def model_names() -> dict[str, str | None]:
    default = os.environ.get("GEMINI_MODEL")
    return {a: os.environ.get(f"GEMINI_MODEL_{a.upper()}") or default for a in AGENT_NAMES}


@contextmanager
def _model_env(model: str):
    previous = os.environ.get("GEMINI_MODEL")
    os.environ["GEMINI_MODEL"] = model
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("GEMINI_MODEL", None)
        else:
            os.environ["GEMINI_MODEL"] = previous


def make_agent_llms(factory=None) -> dict:
    """{agent: llm}; one llm object per distinct model name."""
    if factory is None:
        from src.agents.llm import make_llm as factory
    names = model_names()
    cache: dict[str, object] = {}
    out = {}
    for agent, model in names.items():
        if not model:
            out[agent] = factory()          # lets the adapter raise its usual "GEMINI_MODEL is not set" error
            continue
        if model not in cache:
            with _model_env(model):
                cache[model] = factory()
        out[agent] = cache[model]
    return out
