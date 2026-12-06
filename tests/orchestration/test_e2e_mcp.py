"""End-to-end over REAL MCP servers (ours and Person 1's) with a scripted model instead of Gemini.

Skipped unless ORCH_E2E=1. Needs: P1_DIR (Person 1's project folder), and a validated reportable base run in the
registry (ORCH_E2E_LABEL, default run_0001). Example (PowerShell, repo root):
    $env:ORCH_E2E = "1"; $env:P1_DIR = "C:\\Users\\dell\\p1-repo"; $env:ORCH_E2E_LABEL = "run_0005"
    python -m pytest tests/orchestration/test_e2e_mcp.py -q -s
It checks the plumbing (processes, paths, staging, pinned arguments, token flow, number grounding), not the
quality of Gemini's choices. Publishing writes into <P1_DIR>/outputs/orchestration/<label>/export only.
"""
import asyncio
import os
from pathlib import Path

import pytest

from src.orchestration import servers
from src.orchestration import supervisor as sv
from tests.agents.fakes import ScriptedChatModel, call, say

pytestmark = pytest.mark.skipif(os.environ.get("ORCH_E2E") != "1", reason="set ORCH_E2E=1 (and P1_DIR) to run")
LABEL = os.environ.get("ORCH_E2E_LABEL", "run_0001")

DRAFT = ("Rapport sur le run {l}. Pauvreté (base personne : {{{{analysis.{l}.person_basis}}}}) : S0 "
         "{{{{impact.{l}.S0.poverty_headcount:pct2}}}}, S1 {{{{impact.{l}.S1.poverty_headcount:pct2}}}}, S2 "
         "{{{{impact.{l}.S2.poverty_headcount:pct2}}}}, S3 {{{{impact.{l}.S3.poverty_headcount:pct2}}}}. Écart de "
         "pauvreté S3 : {{{{impact.{l}.S3.poverty_gap:f4}}}}. S3 utilise {{{{budget.{l}.R1.S3.budget_utilization:pct1}}}} "
         "du budget. Résultats conditionnels aux hypothèses, sans causalité.").format(l=LABEL)


def route(choice, n=[0]):
    n[0] += 1
    return call("Route", {"next": choice, "reason": "plan"}, f"rt{n[0]}")


def script(publish: bool):
    ana = [call("ana_check_population", {}, "a1"), call("ana_check_simulation", {}, "a2"),
           call("ana_read_run_metadata", {}, "a3"), call("ana_compute_metrics", {}, "a4")]
    if publish:
        ana.append(call("ana_publish_metrics", {"confirmed": True}, "a5"))
    return ([route("simulateur"), call("sim_validate_output", {"label": LABEL}, "s1"), say("Run validé."),
             route("analyste")] + ana + [say("Analyse terminée."), route("redacteur"),
             call("sim_get_budget_account", {"label": LABEL, "scenario_id": "S3", "run_id": "R1"}, "r1"),
             say(DRAFT), route("FINISH")])


def run_session(publish: bool, approve: bool):
    p1 = servers.default_p1_dir()
    sim_tools, ana_tools = asyncio.run(servers.load_tools(p1))
    assert {"sim_run_scenario", "sim_validate_output"} <= {t.name for t in sim_tools}
    assert {"ana_compute_metrics", "ana_publish_metrics"} <= {t.name for t in ana_tools}
    asked = []
    llm = ScriptedChatModel(script=script(publish))
    ctx = sv.Ctx(llm, sim_tools, ana_tools, label=LABEL, p1_dir=p1, repo_root=servers.REPO_ROOT, publish=publish,
                 approver=lambda r: asked.append(r) or approve,
                 token_issuer=lambda rid: servers.approve_via_cli(rid, p1))
    graph = sv.build_orchestrator(llm, sv.make_runners(ctx))
    final = asyncio.run(graph.ainvoke(sv.initial_state(), {"recursion_limit": 80}))
    return final, asked, p1


def test_full_chain_without_publishing(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    final, asked, _ = run_session(publish=False, approve=False)
    assert [h["status"] for h in final["handoffs"]] == ["ok", "ok", "ok"], final["handoffs"]
    assert final["status"] == "complete" and not asked
    assert "DÉVELOPPEMENT" not in final["report"]
    assert "%" in final["report"] and "{{" not in final["report"]
    print("\n" + final["report"])


def test_publish_with_human_approval_writes_his_export(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    final, asked, p1 = run_session(publish=True, approve=True)
    assert final["status"] == "complete" and len(asked) == 1
    export = Path(p1) / "outputs" / "orchestration" / LABEL / "export"
    assert (export / "scenario_metrics.csv").exists() and (export / "group_impacts.csv").exists()
    assert final["analysis"].get("publish", {}).get("status") == "written"


def test_publish_refused_by_human_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    p1 = servers.default_p1_dir()
    export = Path(p1) / "outputs" / "orchestration" / LABEL / "export"
    for f in export.glob("*") if export.exists() else []:
        f.unlink()
    final, asked, _ = run_session(publish=True, approve=False)
    assert len(asked) == 1 and not list(export.glob("*.csv")) if export.exists() else True
    assert "publish" not in final["analysis"]
