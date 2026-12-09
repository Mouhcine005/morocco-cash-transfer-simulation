"""Regression test for the crash after a provider error (TypeError: 'NoneType' object is not a mapping).

When the supervisor stops the session on a model error, the `finish` node returns {} and LangGraph reports it
as an update whose value is None. run.py must skip such updates instead of merging them."""
import asyncio

import pytest

from src.orchestration import run as run_mod
from src.orchestration import supervisor as sv
from tests.agents.fakes import ScriptedChatModel


@pytest.fixture(autouse=True)
def memory_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))


def test_iter_updates_drops_nodes_that_changed_nothing():
    update = {"finish": None, "supervisor": {"status": "x"}, "analyste": {}}
    assert list(run_mod._iter_updates(update)) == [("supervisor", {"status": "x"})]


def test_a_provider_error_streams_a_none_update_that_run_py_now_skips():
    class Broken(ScriptedChatModel):
        def _generate(self, *a, **k):
            raise RuntimeError("503 UNAVAILABLE")

    async def never(state):
        raise AssertionError("no agent should run: the supervisor fails first")

    graph = sv.build_orchestrator(Broken(script=[]), {a: never for a in sv.PIPELINE_3})

    async def collect():
        return [u async for u in graph.astream(sv.initial_state(), {"recursion_limit": 60}, stream_mode="updates")]

    updates = asyncio.run(collect())
    assert any(delta is None for u in updates for delta in u.values())       # what used to crash the merge
    final: dict = {}
    for u in updates:
        for _node, delta in run_mod._iter_updates(u):
            final = {**final, **delta}
    assert final["status"] == "stopped_model_error"
