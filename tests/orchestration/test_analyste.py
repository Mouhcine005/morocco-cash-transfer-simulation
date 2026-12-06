"""Analyste graph with fake ana_* tools: pinned arguments, finish gate, human approval of the write."""
import asyncio
import json

from langchain_core.tools import StructuredTool

from src.orchestration import analyste as ana
from src.orchestration.staging import Staged
from tests.agents.fakes import ScriptedChatModel, call, say

STAGED = Staged(label="run_0005", results_rel="outputs/orchestration/run_0005/simulation_results.csv",
                metadata_rel="outputs/orchestration/run_0005/run_metadata.json",
                population_rel="data/processed/population.csv", export_rel="outputs/orchestration/run_0005/export",
                annual_budget=2743778411.864933, population_sha256="a" * 64, population_variant="base",
                reportable=True, results_sha256="b" * 64)


def fake_tools(calls, publish_script=None):
    def reply(name, payload):
        def fn(**kw):
            calls.append((name, kw))
            return json.dumps(payload(kw) if callable(payload) else payload)
        return fn

    def tool(name, payload):
        f = reply(name, payload)
        return StructuredTool.from_function(func=lambda **kw: f(**kw), name=name, description=name,
                                            args_schema={"type": "object", "properties": {}, "additionalProperties": True})

    tools = [tool("ana_check_population", {"ok": True}), tool("ana_check_simulation", {"ok": True}),
             tool("ana_read_run_metadata", {"ok": True}),
             tool("ana_compute_metrics", {"ok": True, "summary_by_scenario": {"S0": {"poverty_headcount": 0.05}},
                                          "person_basis": "coef_indiv", "run_status": {"status": "reportable"}})]
    if publish_script is not None:
        tools.append(tool("ana_publish_metrics", publish_script))
    return tools


def run(llm, tools, **kw):
    graph = ana.build_analyste_graph(llm, tools, STAGED, **kw)
    return asyncio.run(graph.ainvoke(ana.initial_state("Analyse le run"), {"recursion_limit": 60}))


def test_data_arguments_are_pinned_by_code_not_by_the_model():
    calls = []
    llm = ScriptedChatModel(script=[
        call("ana_check_simulation", {"simulation_path": "data/mock/evil.csv", "population_path": "x.csv"}, "c1"),
        call("ana_read_run_metadata", {"path": "elsewhere.json"}, "c2"),
        call("ana_compute_metrics", {"annual_budget": 48000, "budget_basis": "sample", "simulation_path": "z.csv"}, "c3"),
        say("Vérifié.")])
    final = run(llm, fake_tools(calls))
    by = {n: kw for n, kw in calls}
    assert by["ana_check_simulation"]["simulation_path"] == STAGED.results_rel
    assert by["ana_check_simulation"]["population_path"] == STAGED.population_rel
    assert by["ana_read_run_metadata"]["path"] == STAGED.metadata_rel
    assert by["ana_compute_metrics"]["annual_budget"] == STAGED.annual_budget
    assert by["ana_compute_metrics"]["budget_basis"] == "weighted"
    assert final["status"] == "complete"


def test_agent_cannot_finish_before_the_required_checks():
    calls = []
    llm = ScriptedChatModel(script=[say("Terminé !"),
                                    call("ana_check_simulation", {}, "c1"), call("ana_read_run_metadata", {}, "c2"),
                                    call("ana_compute_metrics", {}, "c3"), say("Cette fois c'est fait.")])
    final = run(llm, fake_tools(calls))
    assert final["status"] == "complete" and final["gate_retries"] == 1
    assert "have not succeeded yet" in llm.seen[1][-1].content


def test_flagged_incomplete_when_the_model_never_does_the_work():
    llm = ScriptedChatModel(script=[say("fini")] * 3)
    final = run(llm, fake_tools([]), max_gate_retries=2)
    assert final["status"].startswith("incomplete")


def required_calls():
    return [call("ana_check_simulation", {}, "q1"), call("ana_read_run_metadata", {}, "q2"),
            call("ana_compute_metrics", {}, "q3")]


def publish_payload(kw):
    if kw.get("confirmation_token") == "RID1":
        return {"ok": True, "status": "written", "files": {"scenario_metrics": "x"}}
    return {"ok": False, "status": "needs_human_confirmation", "confirmation_request_id": "RID1"}


def test_publish_denied_by_human_writes_nothing():
    calls, asked = [], []
    llm = ScriptedChatModel(script=required_calls() + [call("ana_publish_metrics", {"confirmed": True}, "p1"), say("Refusé.")])
    final = run(llm, fake_tools(calls, publish_payload), approver=lambda r: asked.append(r) or False,
                token_issuer=lambda rid: (_ for _ in ()).throw(AssertionError("no token must be issued")))
    assert asked and asked[0]["args"]["out_dir"] == STAGED.export_rel
    assert not [c for c in calls if c[0] == "ana_publish_metrics"]
    assert "denied_by_human" in [m.content for m in final["messages"] if getattr(m, "name", "") == "ana_publish_metrics"][0]


def test_publish_approved_goes_through_the_token_flow_without_the_model_seeing_it():
    calls, issued = [], []
    llm = ScriptedChatModel(script=required_calls() + [
        call("ana_publish_metrics", {"confirmed": True, "confirmation_token": "INVENTED"}, "p1"), say("Publié.")])
    final = run(llm, fake_tools(calls, publish_payload), approver=lambda r: True,
                token_issuer=lambda rid: issued.append(rid) or (True, "ok"))
    pub = [kw for n, kw in calls if n == "ana_publish_metrics"]
    assert issued == ["RID1"]
    assert pub[0].get("confirmation_token") is None and pub[1]["confirmation_token"] == "RID1"
    assert all(kw["confirmation_token"] != "INVENTED" for kw in pub)
    assert "written" in [m.content for m in final["messages"] if getattr(m, "name", "") == "ana_publish_metrics"][0]


def test_publish_preview_without_confirmed_does_not_ask_a_human():
    calls, asked = [], []
    llm = ScriptedChatModel(script=required_calls() + [call("ana_publish_metrics", {"confirmed": False}, "p1"), say("Aperçu.")])
    run(llm, fake_tools(calls, publish_payload), approver=lambda r: asked.append(r) or True)
    assert not asked and len([c for c in calls if c[0] == "ana_publish_metrics"]) == 1
