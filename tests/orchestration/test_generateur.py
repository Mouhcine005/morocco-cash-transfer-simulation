"""Générateur graph with fake pop_* tools: pinned arguments (no write possible), finish gate, evidence extraction."""
import asyncio
import json

from langchain_core.tools import StructuredTool

from src.orchestration import generateur as gen
from tests.agents.fakes import ScriptedChatModel, call, say

PREVIEW = {"ok": False, "status": "needs_human_confirmation",
           "preview": {"rows": 15970, "poor": 499, "eligible": 1998, "identical_to_existing_population_csv": True}}


def fake_tools(calls, preview=PREVIEW):
    payloads = {"pop_list_raw_files": {"ok": True, "files": []}, "pop_inspect_data": {"ok": True},
                "pop_compare_rgph": {"ok": False, "error": "Fichier introuvable : None"}, "pop_build_population": preview,
                "pop_build_sensitivity_population": {"ok": True}}

    def make(name):
        def fn(**kw):
            calls.append((name, kw))
            return json.dumps(payloads[name])
        return StructuredTool.from_function(func=fn, name=name, description=name,
                                            args_schema={"type": "object", "properties": {}, "additionalProperties": True})
    return [make(n) for n in payloads]


def run(llm, tools, **kw):
    graph = gen.build_generateur_graph(llm, tools, **kw)
    return asyncio.run(graph.ainvoke(gen.initial_state("Contrôle"), {"recursion_limit": 40}))


def required():
    return [call("pop_list_raw_files", {}, "g1"), call("pop_inspect_data", {}, "g2"),
            call("pop_build_population", {}, "g3")]


def test_the_write_cannot_be_armed_and_arguments_are_pinned():
    calls = []
    llm = ScriptedChatModel(script=[call("pop_inspect_data", {"min_cell": 5}, "g1"), call("pop_list_raw_files", {}, "g2"),
                                    call("pop_build_population", {"confirmed": True, "confirmation_token": "INVENTED"}, "g3"),
                                    say("fait")])
    final = run(llm, fake_tools(calls))
    by = {n: kw for n, kw in calls}
    assert by["pop_build_population"] == {"confirmed": False, "confirmation_token": None}
    assert by["pop_inspect_data"]["min_cell"] == 500 and final["status"] == "complete"


def test_the_writing_variant_builder_is_not_offered():
    calls = []
    llm = ScriptedChatModel(script=required() + [call("pop_build_sensitivity_population", {"variant": "pauvre_seul"}, "g4"),
                                                 say("fait")])
    final = run(llm, fake_tools(calls))
    assert not [c for c in calls if c[0] == "pop_build_sensitivity_population"]
    refusal = [m.content for m in final["messages"] if getattr(m, "name", "") == "pop_build_sensitivity_population"][0]
    assert "non disponible" in refusal


def test_agent_cannot_finish_without_the_three_checks():
    calls = []
    llm = ScriptedChatModel(script=[say("terminé"), *required(), say("cette fois")])
    final = run(llm, fake_tools(calls))
    assert final["status"] == "complete" and final["gate_retries"] == 1


def test_compare_rgph_error_does_not_block_and_evidence_comes_from_the_tool_results():
    calls = []
    llm = ScriptedChatModel(script=[call("pop_compare_rgph", {}, "g0")] + required() + [say("ok")])
    final = run(llm, fake_tools(calls))
    found = gen.check_from_messages(final["messages"])
    assert final["status"] == "complete"
    assert found["preview"]["identical_to_existing_population_csv"] is True and found["preview"]["rows"] == 15970


def test_flagged_incomplete_when_the_model_never_does_the_work():
    final = run(ScriptedChatModel(script=[say("fini")] * 3), fake_tools([]), max_gate_retries=2)
    assert final["status"].startswith("incomplete")
