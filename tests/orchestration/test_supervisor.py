"""Supervisor graph: a scripted model stands in for Gemini, so the GRAPH (routing, guardrails, refusal loop,
memory) is tested exactly. It proves nothing about how well Gemini chooses: that needs a real run."""
import asyncio

import pytest

from src.orchestration import handoff as hf
from src.orchestration import supervisor as sv
from tests.agents.fakes import ScriptedChatModel, call


@pytest.fixture(autouse=True)
def memory_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    return tmp_path / "memory.jsonl"


def route(choice, reason="ok", n=[0]):
    n[0] += 1
    return call("Route", {"next": choice, "reason": reason}, f"r{n[0]}")


def ok(agent):
    return hf.make_handoff(agent, "ok", run_label="run_0001", population_variant="base", reportable=True, note="fake")


THREE = sv.PIPELINE_3          # the chain without the Générateur (these tests predate it)


def make_runners(log, fail=(), agents=THREE):
    def runner(name):
        async def _run(state):
            log.append(name)
            if name in fail:
                raise RuntimeError(f"{name} boom")
            extras = {"report": "RAPPORT"} if name == "redacteur" else {}
            return ok(name), extras
        return _run
    return {a: runner(a) for a in agents}


def run(llm, runners, **kw):
    graph = sv.build_orchestrator(llm, runners, **kw)
    return asyncio.run(graph.ainvoke(sv.initial_state(), {"recursion_limit": 60}))


def test_allowed_next_follows_preconditions():
    assert sv.allowed_next([], THREE) == ["simulateur"]
    assert sv.allowed_next([ok("simulateur")], THREE) == ["analyste"]
    assert sv.allowed_next([ok("simulateur"), ok("analyste")], THREE) == ["redacteur"]
    assert sv.allowed_next([ok("simulateur"), ok("analyste"), ok("redacteur")], THREE) == ["FINISH"]


def test_a_failed_agent_can_be_retried_once_then_only_finish():
    bad = hf.make_handoff("simulateur", "failed")
    assert sv.allowed_next([bad], THREE) == ["simulateur"]
    assert sv.allowed_next([bad, bad], THREE) == ["FINISH"]


def test_happy_path_model_chooses_the_order():
    log = []
    llm = ScriptedChatModel(script=[route("simulateur"), route("analyste"), route("redacteur"), route("FINISH")])
    final = run(llm, make_runners(log))
    assert log == ["simulateur", "analyste", "redacteur"]
    assert final["status"] == "complete" and final["report"] == "RAPPORT"
    assert [h["from"] for h in final["handoffs"]] == ["simulateur", "analyste", "redacteur"]


def test_forbidden_choice_is_refused_and_sent_back_to_the_model():
    log = []
    llm = ScriptedChatModel(script=[route("redacteur"), route("simulateur"), route("analyste"), route("redacteur"),
                                    route("FINISH")])
    final = run(llm, make_runners(log))
    assert log == ["simulateur", "analyste", "redacteur"]          # the refused redacteur never ran first
    assert final["invalid"] == 1 and any("refusé" in t for t in final["trace"])
    seen_after_refusal = llm.seen[1][-1].content                    # what the model read on its second turn
    assert "AGENTS AUTORISÉS MAINTENANT : ['simulateur']" in seen_after_refusal and "choix refusé" in seen_after_refusal


def test_finish_before_the_report_is_refused():
    llm = ScriptedChatModel(script=[route("FINISH"), route("simulateur"), route("analyste"), route("redacteur"),
                                    route("FINISH")])
    final = run(llm, make_runners([]))
    assert final["invalid"] == 1 and final["status"] == "complete"


def test_reply_without_route_call_counts_as_invalid():
    from langchain_core.messages import AIMessage
    llm = ScriptedChatModel(script=[AIMessage(content="je commence par l'analyste"), route("simulateur"),
                                    route("analyste"), route("redacteur"), route("FINISH")])
    final = run(llm, make_runners([]))
    assert final["invalid"] == 1 and any("sans appel Route" in t for t in final["trace"])


def test_session_stops_after_too_many_invalid_choices():
    llm = ScriptedChatModel(script=[route("redacteur"), route("analyste"), route("redacteur")])
    log = []
    final = run(llm, make_runners(log), max_invalid=3)
    assert log == [] and final["status"] == "stopped_invalid_routes"


def test_step_limit_ends_the_session():
    llm = ScriptedChatModel(script=[route("redacteur")] * 5)
    final = run(llm, make_runners([]), max_steps=2, max_invalid=9)
    assert final["status"] == "step_limit"


def test_crashing_agent_becomes_a_failed_handoff_and_session_goes_on():
    log = []
    llm = ScriptedChatModel(script=[route("simulateur"), route("simulateur"), route("FINISH")])
    final = run(llm, make_runners(log, fail={"simulateur"}))
    assert [h["status"] for h in final["handoffs"]] == ["failed", "failed"]
    assert "boom" in final["handoffs"][0]["note"] and final["status"] == "incomplete"


def test_handoffs_are_written_to_memory_and_recalled(memory_file):
    llm = ScriptedChatModel(script=[route("simulateur"), route("analyste"), route("redacteur"), route("FINISH")])
    run(llm, make_runners([]))
    assert len(hf.read_memory(path=memory_file)) == 3
    text = hf.summarize_memory(path=memory_file)
    assert "redacteur -> ok" in text and "MEMORY (earlier sessions, last 3" in text and "context only" in text
    llm2 = ScriptedChatModel(script=[route("simulateur"), route("analyste"), route("redacteur"), route("FINISH")])
    graph = sv.build_orchestrator(llm2, make_runners([]))
    asyncio.run(graph.ainvoke(sv.initial_state(sv.default_memory_text()), {"recursion_limit": 60}))
    assert "redacteur -> ok" in llm2.seen[0][-1].content            # the next session reads what the last one did


def test_each_agent_can_use_its_own_model():
    sentinel = {"simulateur": object(), "analyste": object()}
    ctx = sv.Ctx("default", [], [], label="run_0001", p1_dir=".", repo_root=".", llms=sentinel)
    assert ctx.llm_for("simulateur") is sentinel["simulateur"] and ctx.llm_for("analyste") is sentinel["analyste"]
    assert ctx.llm_for("redacteur") == "default"          # no entry: falls back to the shared model


def test_supervisor_prompt_says_memory_is_only_context():
    assert "MÉMOIRE" in sv.SUPERVISOR_PROMPT and "priment" in sv.SUPERVISOR_PROMPT


FOUR = sv.AGENTS


def test_four_agent_chain_starts_with_the_generateur():
    assert sv.allowed_next([], FOUR) == ["generateur"]
    assert sv.allowed_next([ok("generateur")], FOUR) == ["simulateur"]
    assert sv.allowed_next([ok("generateur"), ok("simulateur"), ok("analyste")], FOUR) == ["redacteur"]
    assert sv.allowed_next([ok(a) for a in FOUR], FOUR) == ["FINISH"]


def test_four_agent_happy_path_and_refusal_of_a_choice_that_skips_the_generateur():
    log = []
    llm = ScriptedChatModel(script=[route("analyste"), route("generateur"), route("simulateur"), route("analyste"),
                                    route("redacteur"), route("FINISH")])
    final = run(llm, make_runners(log, agents=FOUR))
    assert log == ["generateur", "simulateur", "analyste", "redacteur"]
    assert final["invalid"] == 1 and final["status"] == "complete"
    assert [h["from"] for h in final["handoffs"]] == list(FOUR)
    assert final["transcript"][0] == "## generateur"


def test_model_error_in_the_supervisor_ends_the_session_cleanly():
    class Broken(ScriptedChatModel):
        def _generate(self, *a, **k):
            raise RuntimeError("503 UNAVAILABLE")
    final = run(Broken(script=[]), make_runners([]))
    assert final["status"] == "stopped_model_error" and any("503" in x for x in final["trace"])
