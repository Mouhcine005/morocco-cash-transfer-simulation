"""End to end over the REAL MCP servers of both projects (simulation, analysis, population) with SCRIPTED models.

Skipped unless ORCH_E2E=1. Needs: P1_DIR (Person 1's folder, default analyse_population/), pyreadstat for the population
server, and a validated reportable base run in the registry (ORCH_E2E_LABEL, default run_0001). PowerShell, repo root:
    $env:ORCH_E2E = "1"; $env:ORCH_E2E_LABEL = "run_0005"
    python -m pytest tests/orchestration/test_e2e_mcp.py -q -s
It checks the plumbing (processes, paths, staging, pinned arguments, hand-offs, token flow, number grounding), not the
quality of Gemini's choices. Publishing writes into <P1_DIR>/outputs/orchestration/<label>/export only.
"""
import asyncio
import os
from pathlib import Path

import pytest

from src.orchestration import demo, servers
from src.orchestration import supervisor as sv

pytestmark = pytest.mark.skipif(os.environ.get("ORCH_E2E") != "1", reason="set ORCH_E2E=1 to run")
LABEL = os.environ.get("ORCH_E2E_LABEL", "run_0001")


def run_session(with_gen: bool, publish: bool = False, approve: bool = False):
    p1 = servers.default_p1_dir()
    tools = asyncio.run(servers.load_all_tools(p1, with_pop=with_gen))
    assert {"sim_run_scenario", "sim_validate_output"} <= {t.name for t in tools["sim"]}
    assert {"ana_compute_metrics", "ana_publish_metrics"} <= {t.name for t in tools["ana"]}
    if with_gen:
        assert tools["pop"], tools["pop_error"]
    asked = []
    llms = demo.demo_llms(LABEL, with_generateur=with_gen, publish=publish)
    ctx = sv.Ctx(llms["supervisor"], tools["sim"], tools["ana"], label=LABEL, p1_dir=p1, repo_root=servers.REPO_ROOT,
                 publish=publish, llms=llms, pop_tools=tools["pop"],
                 approver=lambda r: asked.append(r) or approve, token_issuer=lambda rid: servers.approve_via_cli(rid, p1))
    graph = sv.build_orchestrator(llms["supervisor"], sv.make_runners(ctx))
    final = asyncio.run(graph.ainvoke(sv.initial_state(), {"recursion_limit": 100}))
    return final, asked, p1


def test_four_agent_chain_without_publishing(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    final, asked, _ = run_session(with_gen=True)
    assert [h["from"] for h in final["handoffs"]] == ["generateur", "simulateur", "analyste", "redacteur"]
    assert [h["status"] for h in final["handoffs"]] == ["ok"] * 4, final["handoffs"]
    assert final["status"] == "complete" and not asked
    assert final["invalid"] == 1 and any("choix refusé" in t for t in final["trace"])      # the wrong pick was refused
    assert "identique" in final["handoffs"][0]["note"] and "population vérifiée" in final["handoffs"][1]["note"]
    assert "DÉVELOPPEMENT" not in final["report"] and "%" in final["report"] and "{{" not in final["report"]
    print("\n" + final["report"])


def test_chain_without_the_generateur(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    final, _, _ = run_session(with_gen=False)
    assert [h["from"] for h in final["handoffs"]] == ["simulateur", "analyste", "redacteur"] and final["status"] == "complete"


def test_publish_with_human_approval_writes_his_export(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    final, asked, p1 = run_session(with_gen=False, publish=True, approve=True)
    assert final["status"] == "complete" and len(asked) == 1
    export = Path(p1) / "outputs" / "orchestration" / LABEL / "export"
    assert (export / "scenario_metrics.csv").exists() and (export / "group_impacts.csv").exists()
    assert final["analysis"].get("publish", {}).get("status") == "written"


def test_publish_refused_by_human_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("ORCH_MEMORY", str(tmp_path / "memory.jsonl"))
    p1 = servers.default_p1_dir()
    export = Path(p1) / "outputs" / "orchestration" / LABEL / "export"
    for f in (export.glob("*") if export.exists() else []):
        f.unlink()
    final, asked, _ = run_session(with_gen=False, publish=True, approve=False)
    assert len(asked) == 1 and "publish" not in final["analysis"]
    assert not list(export.glob("*.csv")) if export.exists() else True
