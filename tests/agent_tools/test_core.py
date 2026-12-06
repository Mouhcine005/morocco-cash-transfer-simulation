"""Tests for the tool layer, without MCP or any LLM. Mock population, tmp ledger."""
import asyncio
import json
from pathlib import Path

import pytest

from src.agent_tools import core
from src.agent_tools.core import ToolContext, ToolError
from tests.placeholder_configs import write_placeholder_configs

MOCK = "data/mock/population_mock.csv"


@pytest.fixture
def ctx(tmp_path):
    return ToolContext(root=tmp_path / "runs", population_path=MOCK)


def _run(ctx, **kw):
    args = dict(budget_fraction=0.01, share=0.75, replications=2, base_seed=5)
    args.update(kw)
    return core.run_scenario(ctx, **args)


def test_run_registers_and_labels_increment(ctx):
    a = _run(ctx)
    b = _run(ctx, base_seed=6)
    assert (a["label"], b["label"]) == ("run_0001", "run_0002")
    assert a["reportable"] is False and a["warning"]
    runs = core.list_runs(ctx)
    assert [r["status"] for r in runs] == ["ok", "ok"]
    assert runs[0]["params"]["base_seed"] == 5


def test_budget_account_comes_from_metadata(ctx):
    label = _run(ctx)["label"]
    acc = core.get_budget_account(ctx, label, "S1")
    assert acc["budget_account"]["paid_total"] <= acc["budget_account"]["annual_budget"] * (1 + 1e-9)
    assert core.get_budget_account(ctx, label, "S0")["budget_account"] is None
    assert core.get_budget_account(ctx, label, "S3", "R2")["run_id"] == "R2"


def test_validate_output_passes_and_detects_tampering(ctx):
    label = _run(ctx)["label"]
    assert core.validate_output(ctx, label)["passed"] is True
    path = Path(core.list_runs(ctx)[0]["results_path"])
    text = path.read_text(encoding="utf-8").splitlines()
    text[1] = text[1].replace(",0.0,", ",-5.0,", 1)       # corrupt: negative amount somewhere
    path.write_text("\n".join(text) + "\n", encoding="utf-8")
    res = core.validate_output(ctx, label)
    assert res["passed"] is False and res["problems"]


@pytest.mark.parametrize("kw", [
    dict(replications=0), dict(replications=11), dict(replications=True), dict(base_seed=-1),
    dict(share=1.5), dict(share=-0.1), dict(budget_fraction=0.0), dict(budget_fraction=0.5),
    dict(target="everyone"), dict(mode="prod"),
])
def test_bad_arguments_refused_before_running(ctx, kw):
    with pytest.raises(ToolError):
        _run(ctx, **kw)
    assert core.list_runs(ctx) == []          # nothing ran, nothing recorded


def test_report_mode_refused_on_placeholders_and_mock_and_recorded(ctx):
    with pytest.raises(ToolError, match="mock"):
        _run(ctx, mode="report")
    real_like = ToolContext(root=ctx.root, population_path=MOCK)
    # same population but pretend it is not the mock path: placeholders must still refuse
    other = ToolContext(root=ctx.root, population_path="./" + MOCK,
                       config_dir=write_placeholder_configs(ctx.root.parent / "cfgs"))
    with pytest.raises(ToolError, match="not reportable|placeholder|approved"):
        core.run_scenario(other, 0.01, 0.75, 1, 1, mode="report")
    runs = core.list_runs(other)
    assert runs[-1]["status"] == "failed" and "PlaceholderParameterError" in runs[-1]["error"]
    assert real_like.registry == other.registry


def test_failed_runs_stay_in_registry_and_cannot_be_queried(ctx):
    other = ToolContext(root=ctx.root, population_path="./" + MOCK,
                       config_dir=write_placeholder_configs(ctx.root.parent / "cfgs"))
    with pytest.raises(ToolError):
        core.run_scenario(other, 0.01, 0.75, 1, 1, mode="report")
    label = core.list_runs(other)[0]["label"]
    with pytest.raises(ToolError, match="did not complete"):
        core.get_budget_account(other, label, "S1")
    with pytest.raises(ToolError, match="did not complete"):
        core.validate_output(other, label)


@pytest.mark.parametrize("bad", ["../x", "run_1", "run_0001/../../x", "", "RUN_0001", None, 5])
def test_labels_are_checked(ctx, bad):
    with pytest.raises(ToolError):
        core.get_budget_account(ctx, bad, "S1")


def test_unknown_label_scenario_replication(ctx):
    label = _run(ctx)["label"]
    with pytest.raises(ToolError, match="unknown run"):
        core.get_budget_account(ctx, "run_0099", "S1")
    with pytest.raises(ToolError):
        core.get_budget_account(ctx, label, "S9")
    with pytest.raises(ToolError, match="replication"):
        core.get_budget_account(ctx, label, "S1", "R9")


def test_read_assumptions(ctx):
    text = core.read_assumptions(ToolContext(root=ctx.root, population_path=MOCK))
    assert "D9" in text


def test_registry_is_append_only_json_lines(ctx):
    _run(ctx)
    _run(ctx)
    lines = ctx.registry.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2 and all(json.loads(x)["label"] for x in lines)


# ------------------------------------------------------------- MCP wrapper (no model involved)
def test_mcp_server_exposes_tools_resource_prompt(monkeypatch, ctx):
    pytest.importorskip("mcp")
    from src.agent_tools import server
    monkeypatch.setattr(server, "CTX", ctx)
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert names == {"sim_run_scenario", "sim_list_runs", "sim_get_budget_account", "sim_validate_output"}
    assert [str(r.uri) for r in asyncio.run(server.mcp.list_resources())] == ["docs://model_assumptions"]
    assert [p.name for p in asyncio.run(server.mcp.list_prompts())] == ["simulateur_instructions"]


def test_mcp_call_tool_roundtrip_and_error_text(monkeypatch, ctx):
    pytest.importorskip("mcp")
    from src.agent_tools import server
    monkeypatch.setattr(server, "CTX", ctx)
    out = asyncio.run(server.mcp.call_tool("sim_run_scenario", {
        "budget_fraction": 0.01, "share": 0.75, "replications": 1, "base_seed": 3}))
    assert "run_0001" in str(out)
    with pytest.raises(Exception, match="replications"):
        asyncio.run(server.mcp.call_tool("sim_run_scenario", {
            "budget_fraction": 0.01, "share": 0.75, "replications": 99, "base_seed": 3}))


# ------------------------------------------------------------- population variants (Person 1 sensitivities)
def test_unknown_population_variant_is_refused(ctx):
    with pytest.raises(ToolError, match="population_variant"):
        _run(ctx, population_variant="inventee")
    assert core.list_runs(ctx) == []             # refused before anything is recorded or run


def test_missing_variant_file_is_refused(ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SENSITIVITY_DIR", str(tmp_path / "none"))
    with pytest.raises(ToolError, match="not found"):
        _run(ctx, population_variant="pauvre_seul")


def test_variant_run_records_variant_and_file_names(ctx, tmp_path, monkeypatch):
    import shutil
    sens = tmp_path / "sens"
    sens.mkdir()
    shutil.copy(MOCK, sens / "population_pauvre_seul.csv")
    monkeypatch.setattr(core, "SENSITIVITY_DIR", str(sens))
    res = _run(ctx, population_variant="pauvre_seul")
    entry = core.list_runs(ctx)[0]
    assert entry["population_variant"] == "pauvre_seul"
    assert Path(res["results_path"]).name == "simulation_results_pauvre_seul_dev.csv"
    meta = json.loads(Path(res["metadata_path"]).read_text(encoding="utf-8"))
    assert meta["population"]["variant"] == "pauvre_seul"
    assert core.validate_output(ctx, res["label"])["passed"] is True


def test_default_run_records_base_variant(ctx):
    _run(ctx)
    assert core.list_runs(ctx)[0]["population_variant"] == "base"
