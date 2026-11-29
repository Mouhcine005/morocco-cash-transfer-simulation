"""Tests for src/simulation/scenarios.py (A6-A9, A10 integration). Mock data and placeholders only.

Budgets below are TEST INPUTS, not policy parameters.
"""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from src.simulation.budget import enforce_budget
from src.simulation.population_loader import load_population
from src.simulation.scenarios import (
    SCENARIO_IDS,
    AllocationError,
    BudgetNotSetError,
    ScenarioConfigError,
    allocate,
    allocation_weights,
    assert_reportable,
    load_scenario_config,
    poverty_line_monthly,
)
from src.simulation.shocks import PlaceholderParameterError

MOCK = Path("data/mock/population_mock.csv")
CONFIG = Path("configs/scenarios.yaml")
TEST_BUDGET = 1_000_000.0


@pytest.fixture
def df():
    return load_population(MOCK)


@pytest.fixture
def cfg():
    return load_scenario_config(CONFIG)


def recipients_amounts(result):
    monthly = result.transfers[0]
    return monthly[monthly > 0]


# ---- config ----
def test_repo_config_is_placeholder_with_pending_budget(cfg):
    assert cfg.status == "dev_placeholder"
    assert cfg.annual_budget_mad is None           # D9 pending: not invented
    assert cfg.poverty_line_annual_mad == {"urbain": 4667.0, "rural": 4312.0}
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(cfg)


def test_approved_config_with_budget_is_reportable(cfg):
    assert_reportable(replace(cfg, status="approved", annual_budget_mad=5.0))
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(replace(cfg, status="approved"))  # budget still null


@pytest.mark.parametrize("field,value", [
    ("s3_formula", "unknown"), ("allocation_mode", "nominal"), ("overrun_rule", "prioritisation"),
    ("s2_formula", "tiered"), ("payment_schedule", "lump_sum"), ("s3_zero_gap", "equal_share"),
])
def test_unimplemented_choices_rejected(cfg, field, value):
    with pytest.raises(ScenarioConfigError):
        replace(cfg, **{field: value}).validate()


def test_config_unknown_key_rejected(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text(CONFIG.read_text(encoding="utf-8") + "extra: 1\n", encoding="utf-8")
    with pytest.raises(ScenarioConfigError):
        load_scenario_config(p)


def test_monthly_poverty_line(df, cfg):
    line = poverty_line_monthly(df, cfg)
    urban = (df["urban_rural"] == "urbain").to_numpy()
    assert np.allclose(line[urban], 4667 / 12) and np.allclose(line[~urban], 4312 / 12)


# ---- S0 ----
def test_s0_pays_nothing(df, cfg):
    r = allocate(df, "S0", cfg)
    assert r.transfers.shape == (12, len(df)) and (r.transfers == 0).all()
    assert r.account is None and r.diagnostics["n_recipients"] == 0


# ---- budget handling ----
def test_budget_pending_raises(df, cfg):
    for s in ("S1", "S2", "S3"):
        with pytest.raises(BudgetNotSetError):
            allocate(df, s, cfg)


@pytest.mark.parametrize("scenario", ["S1", "S2", "S3"])
def test_common_budget_respected_and_not_flagged_by_float_noise(df, cfg, scenario):
    r = allocate(df, scenario, cfg, annual_budget=TEST_BUDGET)
    assert r.account.paid_total <= TEST_BUDGET
    assert r.account.budget_utilization > 0.99      # budget is split; only cent rounding is lost
    assert r.account.scaled is False                 # float noise must not look like a real scaling
    assert r.account.basis.startswith("weighted")


def test_same_budget_same_weighted_cost_across_s1_s2_s3(df, cfg):
    costs = [allocate(df, s, cfg, annual_budget=TEST_BUDGET).account.paid_total for s in ("S1", "S2", "S3")]
    assert max(costs) - min(costs) < 0.01 * TEST_BUDGET


# ---- eligibility ----
@pytest.mark.parametrize("scenario", ["S1", "S2", "S3"])
def test_only_eligible_households_are_paid(df, cfg, scenario):
    r = allocate(df, scenario, cfg, annual_budget=TEST_BUDGET)
    elig = df["eligible_baseline"].to_numpy() == 1
    assert (r.transfers[:, ~elig] == 0).all()
    assert r.diagnostics["n_recipients_not_eligible"] == 0


@pytest.mark.parametrize("scenario", ["S1", "S2", "S3"])
def test_equal_monthly_installments(df, cfg, scenario):
    r = allocate(df, scenario, cfg, annual_budget=TEST_BUDGET)
    assert (r.transfers == r.transfers[0]).all()


# ---- S1 / S2 / S3 formulas ----
def test_s1_equal_amount_for_every_eligible_household(df, cfg):
    amounts = recipients_amounts(allocate(df, "S1", cfg, annual_budget=TEST_BUDGET))
    assert len(amounts) == int((df["eligible_baseline"] == 1).sum())
    assert np.ptp(amounts) == 0


def test_s2_transfer_proportional_to_household_size(df, cfg):
    r = allocate(df, "S2", cfg, annual_budget=TEST_BUDGET)
    elig = df["eligible_baseline"].to_numpy() == 1
    per_person = r.transfers[0, elig] / df["household_size"].to_numpy()[elig]
    assert np.allclose(per_person, per_person[0], rtol=1e-3)
    sizes = df["household_size"].to_numpy()[elig]
    assert sizes.max() > sizes.min()                 # the test has something to distinguish


def test_s3_responds_to_poverty_gap(df, cfg):
    r = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET)
    w = allocation_weights(df, "S3", cfg)
    pos = w > 0
    assert pos.sum() >= 2
    ratio = r.transfers[0, pos] / w[pos]
    assert np.allclose(ratio, ratio[0], rtol=1e-3)
    assert (r.transfers[0, ~pos] == 0).all()


def test_s3_formula_variants_differ(df, cfg):
    a = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET).transfers[0]
    b = allocate(df, "S3", replace(cfg, s3_formula="per_person_gap"), annual_budget=TEST_BUDGET).transfers[0]
    assert not np.allclose(a, b)


def test_s3_makes_open_question_q2_visible(df, cfg):
    """Eligible households at/above the line get nothing under S3: counted, never hidden."""
    d = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET).diagnostics
    assert d["n_eligible_without_transfer"] > 0
    assert d["n_recipients"] + d["n_eligible_without_transfer"] == d["n_eligible"]


def test_no_silent_fallback_when_nobody_has_a_gap(df, cfg):
    rich = df.copy()
    rich["equiv_consumption"] = 10_000.0
    with pytest.raises(AllocationError):
        allocate(rich, "S3", cfg, annual_budget=TEST_BUDGET)


# ---- misc ----
def test_unknown_scenario_and_no_weights_for_s0(df, cfg):
    with pytest.raises(ValueError):
        allocate(df, "S9", cfg, annual_budget=TEST_BUDGET)
    with pytest.raises(ValueError):
        allocation_weights(df, "S0", cfg)
    assert SCENARIO_IDS == ("S0", "S1", "S2", "S3")


def test_allocation_is_deterministic(df, cfg):
    a = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET)
    b = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET)
    assert np.array_equal(a.transfers, b.transfers) and a.account == b.account


def test_budget_split_noise_is_not_reported_as_scaling():
    """Regression for budget.py: intended == budget up to float error must not set scaled=True."""
    rng = np.random.default_rng(1)
    for _ in range(200):
        n = int(rng.integers(2, 40))
        hw = rng.uniform(1, 5000, n)
        w = rng.uniform(0, 3, n) * rng.integers(0, 2, n)
        if w.sum() == 0:
            continue
        budget = float(rng.uniform(1e3, 1e9))
        intended = np.tile(budget * w / np.sum(w * hw) / 12, (12, 1))
        _, acc = enforce_budget(intended, hw, budget)
        assert acc.scaled is False
        assert acc.paid_total <= budget * (1 + 1e-9)
