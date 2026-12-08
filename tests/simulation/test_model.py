"""Tests for src/simulation/model.py and household_agent.py (Mesa). Placeholders only.

The key tests check that the Mesa model gives EXACTLY the same numbers as the vectorized core
(allocate + compute_outcomes) for every scenario, on the mock and (if present) the real file.
Budgets, shares and shock parameters below are TEST INPUTS, not policy parameters.
"""
from pathlib import Path

import mesa
import numpy as np
import pytest

from src.simulation.consumption import compute_outcomes, load_consumption_config
from src.simulation.household_agent import HouseholdAgent
from src.simulation.model import CashTransferModel
from src.simulation.population_loader import load_population
from src.simulation.scenarios import allocate, annual_budget_from_fraction, load_scenario_config
from src.simulation.shocks import ShockConfig, generate_shocks

MOCK = Path("data/mock/population_mock.csv")
from src.simulation import paths as _paths  # noqa: E402
REAL = Path(_paths.real_population() or "data/processed/population.csv")   # local copy, else the versioned one
needs_real = pytest.mark.skipif(not REAL.exists(), reason="real population.csv not present locally")
SHOCKS = ShockConfig("dev_placeholder", 0.3, 0.1, 0.4)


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


@pytest.fixture
def df():
    return load_population(MOCK)


def build(df, scenario, scn, con, shocks, budget, share=0.75, **kw):
    return CashTransferModel(df, scenario, shocks, scn, con,
                             annual_budget=budget if scenario != "S0" else None, share=share, rng=1, **kw)


def assert_same_as_core(df, scn, con, shocks, budget, scenario, share=0.75):
    model = build(df, scenario, scn, con, shocks, budget, share).run()
    alloc = allocate(df, scenario, scn, annual_budget=budget if scenario != "S0" else None)
    core = compute_outcomes(df, shocks, alloc.transfers, con, share=share)
    out = model.outcomes()
    assert np.array_equal(model.transfers, alloc.transfers)
    assert np.array_equal(out.consumption_outcome, core.consumption_outcome)
    assert np.array_equal(out.disposable_resources, core.disposable_resources)
    assert np.allclose(out.equiv_consumption_outcome, core.equiv_consumption_outcome, rtol=1e-12, atol=0)
    return model


# ---- structure ----
def test_one_mesa_agent_per_household(df, scn, con):
    shocks = generate_shocks(df["baseline_consumption"], 1, SHOCKS)
    model = build(df, "S1", scn, con, shocks, 1_000_000.0)
    assert isinstance(model, mesa.Model) and len(model.agents) == len(df)
    assert all(isinstance(a, HouseholdAgent) for a in model.agents)
    ids = sorted(a.household_id for a in model.agents)
    assert ids == sorted(df["household_id"])
    first = next(iter(model.agents))
    row = df.iloc[first.row]
    assert first.household_id == row["household_id"] and first.baseline_consumption == row["baseline_consumption"]


def test_twelve_steps_then_error(df, scn, con):
    shocks = generate_shocks(df["baseline_consumption"], 1, SHOCKS)
    model = build(df, "S1", scn, con, shocks, 1_000_000.0)
    with pytest.raises(RuntimeError):
        model.outcomes()                                  # not run yet
    model.run()
    assert model.current_month == 12 and len(model.monthly_summary()) == 12
    with pytest.raises(RuntimeError):
        model.step()                                      # no 13th month
    assert not np.isnan(model.outcomes().consumption_outcome).any()


# ---- equivalence with the vectorized core ----
@pytest.mark.parametrize("scenario", ["S0", "S1", "S2", "S3"])
def test_mesa_equals_vectorized_core_on_mock(df, scn, con, scenario):
    shocks = generate_shocks(df["baseline_consumption"], 11, SHOCKS)
    assert_same_as_core(df, scn, con, shocks, annual_budget_from_fraction(df, 0.01), scenario)


@pytest.mark.parametrize("share", [0.0, 0.5, 1.0])
def test_equivalence_holds_for_all_shares(df, scn, con, share):
    shocks = generate_shocks(df["baseline_consumption"], 12, SHOCKS)
    assert_same_as_core(df, scn, con, shocks, annual_budget_from_fraction(df, 0.005), "S2", share)


def test_equivalence_with_large_shocks_that_hit_the_floor(df, scn, con):
    shocks = generate_shocks(df["baseline_consumption"], 13, ShockConfig("dev_placeholder", 1.0, 0.9, 1.0))
    model = assert_same_as_core(df, scn, con, shocks, annual_budget_from_fraction(df, 0.01), "S1")
    assert (model.outcomes().consumption_outcome >= 0).all()


# ---- model-level data collection ----
def test_monthly_summary_matches_budget_account(df, scn, con):
    shocks = generate_shocks(df["baseline_consumption"], 14, SHOCKS)
    model = build(df, "S3", scn, con, shocks, 1_000_000.0).run()
    summary = model.monthly_summary()
    assert summary["weighted_transfers_paid"].sum() == pytest.approx(model.account.paid_total, rel=1e-9)
    assert (summary["n_recipients"] == model.allocation_diagnostics["n_recipients"]).all()
    w = df["household_weight"].to_numpy()
    expected = (model.outcomes().equiv_consumption_outcome[0] * w).sum() / w.sum()
    assert summary["weighted_mean_equiv_consumption"].iloc[0] == pytest.approx(expected)


def test_s0_summary_has_no_transfers(df, scn, con):
    shocks = generate_shocks(df["baseline_consumption"], 15, SHOCKS)
    model = build(df, "S0", scn, con, shocks, None).run()
    assert model.account is None and (model.monthly_summary()["weighted_transfers_paid"] == 0).all()


# ---- inputs and guards ----
def test_shock_shape_checked(df, scn, con):
    with pytest.raises(ValueError):
        build(df, "S1", scn, con, np.zeros((12, len(df) + 1)), 1_000_000.0)
    bad = np.zeros((12, len(df))); bad[0, 0] = np.nan
    with pytest.raises(ValueError):
        build(df, "S1", scn, con, bad, 1_000_000.0)


def test_placeholders_require_explicit_budget_and_share(df, scn, con):
    from src.simulation.consumption import ConsumptionShareNotSetError
    from src.simulation.scenarios import BudgetNotSetError
    shocks = generate_shocks(df["baseline_consumption"], 1, SHOCKS)
    with pytest.raises(ConsumptionShareNotSetError):
        CashTransferModel(df, "S1", shocks, scn, con, annual_budget=1_000_000.0)
    with pytest.raises(BudgetNotSetError):
        CashTransferModel(df, "S1", shocks, scn, con, share=0.5)


def test_pauvre_only_target_passes_through(df, scn, con):
    shocks = generate_shocks(df["baseline_consumption"], 16, SHOCKS)
    a = build(df, "S1", scn, con, shocks, 1_000_000.0, target="eligible").run()
    b = build(df, "S1", scn, con, shocks, 1_000_000.0, target="pauvre_only").run()
    assert b.allocation_diagnostics["n_recipients"] < a.allocation_diagnostics["n_recipients"]


def test_input_population_not_modified(df, scn, con):
    before = df.copy(deep=True)
    shocks = generate_shocks(df["baseline_consumption"], 1, SHOCKS)
    build(df, "S2", scn, con, shocks, 1_000_000.0).run()
    assert df.equals(before)


# ---- real file (optional) ----
@needs_real
@pytest.mark.parametrize("scenario", ["S0", "S1", "S3"])
def test_mesa_equals_core_on_real_population(scn, con, scenario):
    real = load_population(REAL)
    shocks = generate_shocks(real["baseline_consumption"], 21, SHOCKS)
    model = assert_same_as_core(real, scn, con, shocks, annual_budget_from_fraction(real, 0.005), scenario)
    assert len(model.agents) == 15970
