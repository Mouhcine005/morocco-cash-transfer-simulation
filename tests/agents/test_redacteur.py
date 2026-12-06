"""Tests for grounding.py and the Rédacteur graph (scripted model, in-process tools)."""
import asyncio

import pytest
from langchain_core.messages import HumanMessage, ToolMessage

from src.agent_tools import core
from src.agent_tools.core import ToolContext
from src.agents.grounding import DEV_BANNER, build_facts, check_report, render_report
from src.agents.redacteur import build_redacteur_graph, initial_state
from src.agents.tools import build_local_tools
from tests.agents.fakes import ScriptedChatModel, call, say

MOCK = "data/mock/population_mock.csv"
OK_ARGS = {"budget_fraction": 0.01, "share": 0.75, "replications": 1, "base_seed": 5}
FACTS = {"budget.run_0001.R1.S3.budget_utilization": 0.4882, "budget.run_0001.R1.S3.annual_budget": 2039199.94,
         "meta.run_0001.reportable": "false"}


@pytest.fixture
def ctx(tmp_path):
    c = ToolContext(root=tmp_path / "runs", population_path=MOCK)
    core.run_scenario(c, **OK_ARGS)
    return c


def _run(llm, ctx, **kw):
    graph = build_redacteur_graph(llm, build_local_tools(ctx), **kw)
    return asyncio.run(graph.ainvoke(initial_state("Write the report on run_0001."), {"recursion_limit": 60}))


GOOD = ("# Rapport sur run_0001\nPour R1, S3 utilise {{budget.run_0001.R1.S3.budget_utilization:pct1}} du budget "
        "annuel de {{budget.run_0001.R1.S3.annual_budget:num0}} MAD (voir D9).")
TOOLS = [call("sim_list_runs", {}, "a"), call("sim_get_budget_account", {"label": "run_0001", "scenario_id": "S3"}, "b")]


# ---------------------------------------------------------------- grounding functions
def test_identifiers_are_allowed_but_bare_numbers_are_not():
    assert check_report("run_0001, R1, S3, D9, D10a, 2014\n1. Premier point", FACTS) == []
    bad = check_report("S3 utilise 48.8% du budget de 2039199 MAD", FACTS)
    assert len(bad) == 1 and "48.8" in bad[0] and "2039199" in bad[0]


def test_unknown_key_unknown_format_and_text_fact_format():
    assert "unknown fact key" in check_report("{{budget.run_0001.R1.S3.nope}}", FACTS)[0]
    assert "unknown format" in check_report("{{budget.run_0001.R1.S3.annual_budget:xyz}}", FACTS)[0]
    assert "text fact" in check_report("{{meta.run_0001.reportable:pct1}}", FACTS)[0]
    assert "similar keys" in check_report("{{budget.run_0002.R1.S3.budget_utilization}}", FACTS)[0]


def test_no_facts_means_no_report():
    assert "no tool output" in check_report("rien", {})[0]


def test_render_inserts_values_and_banner():
    out = render_report("U={{budget.run_0001.R1.S3.budget_utilization:pct1}} B={{budget.run_0001.R1.S3.annual_budget:num0}}", FACTS)
    assert out.startswith(DEV_BANNER) and "U=48.8%" in out and "B=2,039,200" in out


def test_banner_absent_only_when_every_run_is_reportable():
    facts = {**FACTS, "meta.run_0001.reportable": "true"}
    assert not render_report("ok", facts).startswith(DEV_BANNER)


def test_facts_equal_what_the_tool_returned(ctx):
    expected = core.get_budget_account(ctx, "run_0001", "S3")["budget_account"]["budget_utilization"]
    llm = ScriptedChatModel(script=TOOLS + [say(GOOD)])
    state = _run(llm, ctx)
    facts = build_facts(state["messages"])
    assert facts["budget.run_0001.R1.S3.budget_utilization"] == expected
    assert facts["run.run_0001.budget_fraction"] == 0.01 and facts["meta.run_0001.reportable"] == "false"


# ---------------------------------------------------------------- graph
def test_grounded_report_is_rendered_by_code(ctx):
    state = _run(ScriptedChatModel(script=TOOLS + [say(GOOD)]), ctx)
    acct = core.get_budget_account(ctx, "run_0001", "S3")["budget_account"]
    assert state["status"] == "complete" and state["retries"] == 0
    assert f"{acct['budget_utilization'] * 100:.1f}%" in state["report"]
    assert f"{acct['annual_budget']:,.0f}" in state["report"]
    assert state["report"].startswith(DEV_BANNER)


def test_typed_number_is_sent_back_then_fixed(ctx):
    llm = ScriptedChatModel(script=TOOLS + [say("S3 utilise 48.8% du budget."), say(GOOD)])
    state = _run(llm, ctx)
    reminders = [m for m in state["messages"] if isinstance(m, HumanMessage) and "refused by the number check" in m.content]
    assert state["status"] == "complete" and state["retries"] == 1
    assert len(reminders) == 1 and "48.8" in reminders[0].content


def test_stubborn_model_gets_no_report_at_all(ctx):
    bad = say("S3 utilise 48.8% du budget.")
    state = _run(ScriptedChatModel(script=TOOLS + [bad, bad, bad]), ctx, max_retries=2)
    assert state["status"] == "ungrounded" and state["report"] == "" and state["problems"]


def test_report_without_calling_tools_is_refused(ctx):
    state = _run(ScriptedChatModel(script=[say("Tout va bien."), say("Encore."), say("Toujours.")]), ctx, max_retries=2)
    assert state["status"] == "ungrounded" and "no tool output" in state["problems"][0]


def test_redacteur_cannot_launch_runs(ctx):
    before = len(core.list_runs(ctx))
    llm = ScriptedChatModel(script=[call("sim_run_scenario", OK_ARGS, "x")] + TOOLS + [say(GOOD)])
    state = _run(llm, ctx)
    first = [m for m in state["messages"] if isinstance(m, ToolMessage) and m.name == "sim_run_scenario"][0]
    assert first.status == "error" and len(core.list_runs(ctx)) == before
    assert state["status"] == "complete"
