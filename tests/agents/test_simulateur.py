"""Tests for the Simulateur graph with a scripted model (no key, no network) and the in-process tools."""
import asyncio
import json

import pytest
from langchain_core.messages import HumanMessage, ToolMessage

from src.agent_tools import core
from src.agent_tools.core import ToolContext
from src.agents.simulateur import (SYSTEM_PROMPT, build_simulateur_graph, initial_state, parse_registry,
                                   summarize_registry)
from src.agents.tools import build_local_tools
from tests.agents.fakes import ScriptedChatModel, call, say
from tests.placeholder_configs import write_placeholder_configs

MOCK = "data/mock/population_mock.csv"
OK_ARGS = {"budget_fraction": 0.01, "share": 0.75, "replications": 1, "base_seed": 5}


@pytest.fixture
def ctx(tmp_path):
    return ToolContext(root=tmp_path / "runs", population_path=MOCK)


def _run(llm, ctx, task="Run the scenarios.", **kw):
    graph = build_simulateur_graph(llm, build_local_tools(ctx), **kw)
    return asyncio.run(graph.ainvoke(initial_state(task), {"recursion_limit": 60}))


def _tool_msgs(state, name):
    return [m for m in state["messages"] if isinstance(m, ToolMessage) and m.name == name]


def test_happy_path_run_validate_finish(ctx):
    llm = ScriptedChatModel(script=[call("sim_run_scenario", OK_ARGS, "c1"),
                                    call("sim_validate_output", {"label": "run_0001"}, "c2"),
                                    say("Done: run_0001 validated.")])
    state = _run(llm, ctx)
    assert state["status"] == "complete"
    assert state["runs_created"] == ["run_0001"] and state["validated"] == ["run_0001"]
    assert state["gate_retries"] == 0
    assert core.list_runs(ctx)[0]["status"] == "ok"


def test_gate_sends_agent_back_when_run_is_not_validated(ctx):
    llm = ScriptedChatModel(script=[call("sim_run_scenario", OK_ARGS, "c1"),
                                    say("All good!"),                                   # tries to finish early
                                    call("sim_validate_output", {"label": "run_0001"}, "c2"),
                                    say("Now validated.")])
    state = _run(llm, ctx)
    assert state["status"] == "complete" and state["gate_retries"] == 1
    reminders = [m for m in state["messages"] if isinstance(m, HumanMessage) and "Not finished" in m.content]
    assert len(reminders) == 1 and "run_0001" in reminders[0].content


def test_gate_gives_up_after_max_retries_and_flags_status(ctx):
    llm = ScriptedChatModel(script=[call("sim_run_scenario", OK_ARGS, "c1"), say("done"), say("done"), say("done")])
    state = _run(llm, ctx, max_gate_retries=2)
    assert state["status"].startswith("unvalidated") and "run_0001" in state["status"]
    assert state["gate_retries"] == 2


def test_tool_refusal_comes_back_as_text_and_agent_can_correct(ctx):
    bad = {**OK_ARGS, "replications": 99}
    llm = ScriptedChatModel(script=[call("sim_run_scenario", bad, "c1"),
                                    call("sim_run_scenario", OK_ARGS, "c2"),
                                    call("sim_validate_output", {"label": "run_0001"}, "c3"),
                                    say("Corrected and validated.")])
    state = _run(llm, ctx)
    first = _tool_msgs(state, "sim_run_scenario")[0]
    assert first.status == "error" and "replications must be" in first.content
    assert state["status"] == "complete" and state["validated"] == ["run_0001"]
    # the failed attempt (refused before running) left nothing in the registry
    assert [r["label"] for r in core.list_runs(ctx)] == ["run_0001"]


def test_failed_run_needs_no_validation(ctx):
    # report mode on a non-mock path with placeholder configs: refused and recorded as failed
    other = ToolContext(root=ctx.root, population_path="./" + MOCK,
                       config_dir=write_placeholder_configs(ctx.root.parent / "cfgs"))
    llm = ScriptedChatModel(script=[call("sim_run_scenario", {**OK_ARGS, "mode": "report"}, "c1"),
                                    say("The report run was refused; nothing to validate.")])
    state = _run(llm, other)
    assert state["status"] == "complete" and state["runs_created"] == []
    assert core.list_runs(other)[0]["status"] == "failed"


def test_memory_node_tells_the_agent_about_previous_runs(ctx):
    core.run_scenario(ctx, **OK_ARGS)                      # a run from a "previous session"
    llm = ScriptedChatModel(script=[say("I see run_0001.")])
    state = _run(llm, ctx)
    memory = [m for m in llm.seen[0] if isinstance(m, HumanMessage) and "MEMORY" in m.content]
    assert memory and "run_0001" in memory[0].content and "[ok]" in memory[0].content
    assert state["runs_created"] == []                     # old runs are not this session's duty


def test_step_limit_stops_a_looping_agent(ctx):
    llm = ScriptedChatModel(script=[call("sim_list_runs", {}, f"c{i}") for i in range(10)])
    state = _run(llm, ctx, max_steps=3)
    assert state["status"] == "step_limit" and state["steps"] == 3


def test_summarize_registry_handles_empty_and_failed():
    assert "empty" in summarize_registry([])
    text = summarize_registry([{"label": "run_0001", "status": "failed", "params": {}, "error": "boom"}])
    assert "failed" in text and "boom" in text


def test_mcp_tools_end_to_end_with_scripted_model(tmp_path):
    """Real MCP server over stdio + discovered tools; only the model is scripted."""
    from src.agents.tools import load_mcp_tools
    env = {"CASH_SIM_RUNS_DIR": str(tmp_path / "runs"), "CASH_SIM_POPULATION": MOCK}

    async def go():
        tools = await load_mcp_tools(env)
        assert {t.name for t in tools} == {"sim_run_scenario", "sim_list_runs", "sim_get_budget_account", "sim_validate_output"}
        llm = ScriptedChatModel(script=[call("sim_run_scenario", OK_ARGS, "c1"),
                                        call("sim_validate_output", {"label": "run_0001"}, "c2"),
                                        say("ok")])
        graph = build_simulateur_graph(llm, tools)
        return await graph.ainvoke(initial_state("go"), {"recursion_limit": 60})

    state = asyncio.run(go())
    assert state["status"] == "complete" and state["validated"] == ["run_0001"]
    ledger = (tmp_path / "runs" / "registry.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert json.loads(ledger[0])["status"] == "ok"


ENTRY = {"label": "run_0001", "status": "ok", "mode": "dev", "params": {"seed": 1}}


@pytest.mark.parametrize("raw", [
    [ENTRY],                                                                   # in-process list
    [{"type": "text", "text": json.dumps(ENTRY)}],                             # MCP: one block per element
    [{"type": "text", "text": json.dumps([ENTRY])}],                           # MCP: one block with the list
    json.dumps([ENTRY]),                                                       # plain JSON string
    ENTRY,                                                                     # a single dict
])
def test_parse_registry_accepts_every_shape_list_runs_can_come_back_in(raw):
    assert [e["label"] for e in parse_registry(raw)] == ["run_0001"]


@pytest.mark.parametrize("raw", [[], "", "not json", None, 5, [{"type": "text", "text": "nope"}]])
def test_parse_registry_returns_empty_for_nothing_usable(raw):
    assert parse_registry(raw) == []


def test_memory_node_works_over_real_mcp_with_a_non_empty_registry(tmp_path):
    """Regression: the first real Gemini run showed 'could not read the run registry (KeyError: label)'."""
    from src.agents.tools import load_mcp_tools
    runs_dir = tmp_path / "runs"
    core.run_scenario(ToolContext(root=runs_dir, population_path=MOCK), **OK_ARGS)      # a previous session
    env = {"CASH_SIM_RUNS_DIR": str(runs_dir), "CASH_SIM_POPULATION": MOCK}

    async def go():
        llm = ScriptedChatModel(script=[say("I see the previous run.")])
        graph = build_simulateur_graph(llm, await load_mcp_tools(env))
        await graph.ainvoke(initial_state("status?"), {"recursion_limit": 60})
        return llm.seen[0]

    seen = asyncio.run(go())
    memory = [m for m in seen if isinstance(m, HumanMessage) and "MEMORY" in m.content]
    assert memory and "run_0001" in memory[0].content and "could not read" not in memory[0].content


def test_prompt_forbids_substituting_a_refused_user_value():
    assert "ne le remplace" in SYSTEM_PROMPT and "mode='report'" in SYSTEM_PROMPT
