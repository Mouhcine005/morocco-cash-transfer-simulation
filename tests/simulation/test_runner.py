"""Tests for src/simulation/runner.py (Step 11). Budgets, shares and shocks are TEST INPUTS only."""
import json
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.simulation.consumption import load_consumption_config
from src.simulation.population_loader import load_population
from src.simulation.runner import RESULT_COLUMNS, RunnerError, run_experiment
from src.simulation.scenarios import (BudgetNotSetError, annual_budget_from_fraction,
                                      load_scenario_config)
from src.simulation.shocks import PlaceholderParameterError, ShockConfig

MOCK = Path("data/mock/population_mock.csv")
from src.simulation import paths as _paths  # noqa: E402
REAL = Path(_paths.real_population() or "data/processed/population.csv")   # local copy, else the versioned one
needs_real = pytest.mark.skipif(not REAL.exists(), reason="real population.csv not present locally")
SHOCKS = ShockConfig("dev_placeholder", 0.3, 0.1, 0.4)


@pytest.fixture
def pop():
    return load_population(MOCK)


@pytest.fixture
def scn():
    """Pre-approval placeholder state; the repo config itself is approved since 2026-12-06."""
    from dataclasses import replace
    return replace(load_scenario_config("configs/scenarios.yaml"), status="dev_placeholder", annual_budget_mad=None)


@pytest.fixture
def con():
    from dataclasses import replace
    return replace(load_consumption_config("configs/consumption.yaml"), status="dev_placeholder",
                   transfer_consumption_share=None)


def _run(pop, scn, con, **kw):
    args = dict(n_replications=2, base_seed=5, annual_budget=annual_budget_from_fraction(pop, 0.01), share=0.75)
    args.update(kw)
    return run_experiment(pop, scn, SHOCKS, con, **args)


def test_shape_columns_and_validator(pop, scn, con):
    res = _run(pop, scn, con)
    df = res.results
    assert list(df.columns) == RESULT_COLUMNS
    assert len(df) == 2 * 4 * 12 * len(pop)
    assert res.metadata["output"]["n_rows"] == len(df)
    assert set(df["scenario_id"]) == {"S0", "S1", "S2", "S3"}
    assert df["run_id"].unique().tolist() == ["R1", "R2"]
    assert (df["month"].between(1, 12)).all()


def test_shocks_matched_across_scenarios_and_differ_across_replications(pop, scn, con):
    df = _run(pop, scn, con).results
    key = ["run_id", "month", "household_id"]
    for rid, g in df.groupby("run_id"):
        wide = g.pivot(index=key[1:], columns="scenario_id", values="economic_shock")
        for s in ("S1", "S2", "S3"):
            assert (wide[s] == wide["S0"]).all()
    r1 = df[(df.run_id == "R1") & (df.scenario_id == "S0")]["economic_shock"].to_numpy()
    r2 = df[(df.run_id == "R2") & (df.scenario_id == "S0")]["economic_shock"].to_numpy()
    assert not np.array_equal(r1, r2)


def test_deterministic(pop, scn, con):
    a = _run(pop, scn, con).results
    b = _run(pop, scn, con).results
    pd.testing.assert_frame_equal(a, b)


def test_s0_has_no_transfers_and_budget_respected(pop, scn, con):
    res = _run(pop, scn, con)
    df = res.results
    assert (df[df.scenario_id == "S0"]["transfer_amount"] == 0).all()
    budget = res.metadata["annual_budget_mad"]
    for run in res.metadata["runs"].values():
        assert run["scenarios"]["S0"]["budget_account"] is None
        for sid in ("S1", "S2", "S3"):
            assert run["scenarios"][sid]["budget_account"]["paid_total"] <= budget * (1 + 1e-9)
    w = df["household_weight"]
    paid = (df["transfer_amount"] * w).groupby([df.run_id, df.scenario_id]).sum()
    assert (paid <= budget * (1 + 1e-9)).all()


def test_no_negative_zero_and_cent_rounding(pop, scn, con):
    df = _run(pop, scn, con).results
    for col in ["economic_shock", "transfer_amount", "disposable_resources",
                "consumption_outcome", "equiv_consumption_outcome"]:
        assert not np.signbit(df.loc[df[col] == 0, col]).any()
        assert np.allclose(df[col] * 100, np.round(df[col] * 100), atol=1e-6)


def test_dev_files_written_with_suffix_and_streamed(pop, scn, con, tmp_path):
    res = _run(pop, scn, con, out_dir=tmp_path, population_path=MOCK)
    assert res.results is None                       # streamed, not kept in memory
    csv = tmp_path / "simulation_results_dev.csv"
    meta = json.loads((tmp_path / "run_metadata_dev.json").read_text(encoding="utf-8"))
    assert csv.exists() and not (tmp_path / "simulation_results.csv").exists()
    assert meta["reportable"] is False and meta["warning"]
    assert meta["population"]["sha256"] and meta["population"]["n_households"] == len(pop)
    back = pd.read_csv(csv, dtype={"household_id": str, "run_id": str, "scenario_id": str})
    assert len(back) == meta["output"]["n_rows"]
    assert list(back.columns) == RESULT_COLUMNS
    # rerun overwrites, never appends
    _run(pop, scn, con, out_dir=tmp_path)
    assert len(pd.read_csv(csv)) == len(back)


def test_missing_budget_or_share_is_refused(pop, scn, con):
    with pytest.raises(BudgetNotSetError):
        run_experiment(pop, scn, SHOCKS, con, n_replications=1, base_seed=1, share=0.75)
    with pytest.raises(RuntimeError, match="share"):
        run_experiment(pop, scn, SHOCKS, con, n_replications=1, base_seed=1,
                       annual_budget=annual_budget_from_fraction(pop, 0.01))


def test_report_mode_refuses_placeholders_and_overrides(pop, scn, con):
    with pytest.raises(PlaceholderParameterError):
        run_experiment(pop, scn, SHOCKS, con, n_replications=1, base_seed=1, mode="report")
    with pytest.raises(RunnerError, match="overrides"):
        run_experiment(pop, scn, SHOCKS, con, n_replications=1, base_seed=1, mode="report", share=0.5)


def test_report_mode_runs_with_approved_configs(pop, scn, con, tmp_path):
    # `approved` here is a TEST FLAG built in the test; real approval is a team decision (D9-D11)
    scn_a = replace(scn, status="approved", annual_budget_mad=annual_budget_from_fraction(pop, 0.01))
    shk_a = replace(SHOCKS, status="approved")
    con_a = replace(con, status="approved", transfer_consumption_share=0.75)
    res = run_experiment(pop, scn_a, shk_a, con_a, n_replications=1, base_seed=3, mode="report", out_dir=tmp_path)
    assert res.metadata["reportable"] is True and res.metadata["warning"] is None
    assert (tmp_path / "simulation_results.csv").exists() and (tmp_path / "run_metadata.json").exists()


@pytest.mark.parametrize("bad", [0, -1, True, 1.5])
def test_bad_replications(pop, scn, con, bad):
    with pytest.raises(RunnerError):
        _run(pop, scn, con, n_replications=bad)


def test_bad_scenarios_and_mode(pop, scn, con):
    with pytest.raises(RunnerError):
        _run(pop, scn, con, scenarios=("S0", "S9"))
    with pytest.raises(RunnerError):
        _run(pop, scn, con, scenarios=("S1", "S1"))
    with pytest.raises(RunnerError):
        _run(pop, scn, con, mode="prod")


def test_pauvre_only_target_is_recorded(pop, scn, con):
    res = _run(pop, scn, con, target="pauvre_only", n_replications=1)
    assert res.metadata["target"] == "pauvre_only"


@needs_real
def test_real_file_one_replication_passes_validator(scn, con):
    real = load_population(REAL)
    res = run_experiment(real, scn, SHOCKS, con, n_replications=1, base_seed=21,
                         annual_budget=annual_budget_from_fraction(real, 0.005), share=0.75)
    assert len(res.results) == 4 * 12 * len(real)
