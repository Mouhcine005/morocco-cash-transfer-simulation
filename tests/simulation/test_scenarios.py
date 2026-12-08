"""Tests for src/simulation/scenarios.py (A6-A9, A10 integration). Mock data and placeholders only.

Budgets below are TEST INPUTS, not policy parameters. Tests marked "real file" run only if
data/processed/population.csv (Person 1's real population, git-ignored) is present locally.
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
    annual_budget_from_fraction,
    assert_reportable,
    load_scenario_config,
    poverty_gap,
    poverty_line_monthly,
    target_mask,
    weighted_annual_consumption,
)
from src.simulation.shocks import PlaceholderParameterError

MOCK = Path("data/mock/population_mock.csv")
from src.simulation import paths as _paths  # noqa: E402
REAL = Path(_paths.real_population() or "data/processed/population.csv")   # local copy, else the versioned one
CONFIG = Path("configs/scenarios.yaml")
TEST_BUDGET = 1_000_000.0
needs_real = pytest.mark.skipif(not REAL.exists(), reason="real population.csv not present locally")


@pytest.fixture
def df():
    return load_population(MOCK)


@pytest.fixture
def cfg():
    """Pre-approval placeholder state (budget pending); the repo file itself is approved since 2026-12-06."""
    return replace(load_scenario_config(CONFIG), status="dev_placeholder", annual_budget_mad=None)


@pytest.fixture
def cfg_split(cfg):
    """S3 in budget_split mode (whole budget split in proportion to the gap)."""
    return replace(cfg, s3_mode="budget_split")


def recipients_amounts(result):
    monthly = result.transfers[0]
    return monthly[monthly > 0]


# ---- config ----
def test_repo_config_is_approved_with_decided_budget():
    repo = load_scenario_config(CONFIG)
    assert repo.status == "approved" and repo.annual_budget_mad == 2743778411.864933   # D9
    assert repo.poverty_line_annual_mad == {"urbain": 4667.0, "rural": 4312.0}
    assert repo.s3_mode == "gap_closure" and repo.s3_gap_multiple == 1.0               # D10
    assert repo.budget_dev_fractions == (0.001, 0.005, 0.01)
    assert_reportable(repo)


def test_placeholder_state_is_not_reportable(cfg):
    assert cfg.status == "dev_placeholder" and cfg.annual_budget_mad is None
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(cfg)


def test_approved_config_with_budget_is_reportable(cfg):
    assert_reportable(replace(cfg, status="approved", annual_budget_mad=5.0))
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(replace(cfg, status="approved"))  # budget still null


@pytest.mark.parametrize("field,value", [
    ("s3_formula", "unknown"), ("allocation_mode", "nominal"), ("overrun_rule", "prioritisation"),
    ("s2_formula", "tiered"), ("payment_schedule", "lump_sum"), ("s3_zero_gap", "equal_share"),
    ("s3_mode", "capped"), ("s3_gap_multiple", 0.0), ("s3_gap_multiple", -1.0),
    ("budget_dev_fractions", (0.0,)), ("budget_dev_fractions", (1.5,)),
])
def test_invalid_choices_rejected(cfg, field, value):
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


# ---- budget helpers ----
def test_weighted_annual_consumption_mock(df):
    assert weighted_annual_consumption(df) == pytest.approx(407_839_988.4, rel=1e-9)


def test_budget_from_fraction(df):
    assert annual_budget_from_fraction(df, 0.01) == pytest.approx(0.01 * weighted_annual_consumption(df))
    for bad in (0, -0.1, 1.5, True):
        with pytest.raises(ValueError):
            annual_budget_from_fraction(df, bad)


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


@pytest.mark.parametrize("scenario", ["S1", "S2"])
def test_budget_split_spends_budget_without_false_scaling_flag(df, cfg, scenario):
    r = allocate(df, scenario, cfg, annual_budget=TEST_BUDGET)
    assert r.account.paid_total <= TEST_BUDGET
    assert r.account.budget_utilization > 0.99      # only cent rounding is lost
    assert r.account.scaled is False                 # float noise must not look like a real scaling
    assert r.account.basis.startswith("weighted")
    assert r.diagnostics["unused_budget"] == pytest.approx(TEST_BUDGET - r.account.paid_total)


def test_same_budget_same_cost_in_budget_split_mode(df, cfg_split):
    costs = [allocate(df, s, cfg_split, annual_budget=TEST_BUDGET).account.paid_total for s in ("S1", "S2", "S3")]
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


# ---- S1 / S2 ----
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


# ---- S3, gap_closure mode (default) ----
def test_s3_gap_closure_closes_the_gap_and_leaves_unused_budget(df, cfg):
    big = 1_000_000_000.0                             # test input far above the gap cost
    r = allocate(df, "S3", cfg, annual_budget=big)
    assert r.account.scaled is False
    assert r.diagnostics["unused_budget"] > 0.9 * big  # most of the budget is deliberately unused
    gap = poverty_gap(df, cfg)
    poor = gap > 0
    size = df["household_size"].to_numpy(float)
    line = poverty_line_monthly(df, cfg)
    after = (df["baseline_consumption"].to_numpy(float) + r.transfers[0]) / size
    # equiv_consumption is stored rounded to 2 decimals (up to 0.005 MAD per person), and transfers are
    # rounded down to the cent (up to 0.01 MAD per household): the gap closes up to these two rounding errors.
    assert (after[poor] >= line[poor] - 0.005 - 0.01 / size[poor] - 1e-9).all()
    assert (r.transfers[0, ~poor] == 0).all()


def test_s3_gap_closure_scales_proportionally_when_over_budget(df, cfg):
    r = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET)   # below the mock's gap cost
    assert r.account.scaled and r.account.paid_total <= TEST_BUDGET
    assert r.account.budget_utilization > 0.99
    size = df["household_size"].to_numpy(float)
    gap = poverty_gap(df, cfg)
    poor = gap > 0
    share_of_gap = r.transfers[0, poor] / (size[poor] * gap[poor])
    assert np.allclose(share_of_gap, share_of_gap[0], rtol=1e-2)
    assert 0 < share_of_gap[0] < 1


def test_s3_gap_multiple_scales_intended_transfer(df, cfg):
    big = 1_000_000_000.0
    one = allocate(df, "S3", cfg, annual_budget=big).transfers[0]
    half = allocate(df, "S3", replace(cfg, s3_gap_multiple=0.5), annual_budget=big).transfers[0]
    assert np.allclose(half, one / 2, atol=0.011)


def test_s3_makes_open_question_q2_visible(df, cfg):
    """Eligible households at/above the line get nothing under S3: counted, never hidden."""
    d = allocate(df, "S3", cfg, annual_budget=TEST_BUDGET).diagnostics
    assert d["n_eligible_without_transfer"] > 0
    assert d["n_recipients"] + d["n_eligible_without_transfer"] == d["n_eligible"]


def test_no_silent_fallback_when_nobody_has_a_gap(df, cfg, cfg_split):
    rich = df.copy()
    rich["equiv_consumption"] = 10_000.0
    for c in (cfg, cfg_split):
        with pytest.raises(AllocationError):
            allocate(rich, "S3", c, annual_budget=TEST_BUDGET)


# ---- S3, budget_split mode ----
def test_s3_budget_split_responds_to_poverty_gap(df, cfg_split):
    r = allocate(df, "S3", cfg_split, annual_budget=TEST_BUDGET)
    w = allocation_weights(df, "S3", cfg_split)
    pos = w > 0
    assert pos.sum() >= 2
    ratio = r.transfers[0, pos] / w[pos]
    assert np.allclose(ratio, ratio[0], rtol=1e-3)
    assert (r.transfers[0, ~pos] == 0).all()


def test_s3_formula_variants_differ(df, cfg_split):
    a = allocate(df, "S3", cfg_split, annual_budget=TEST_BUDGET).transfers[0]
    b = allocate(df, "S3", replace(cfg_split, s3_formula="per_person_gap"), annual_budget=TEST_BUDGET).transfers[0]
    assert not np.allclose(a, b)


# ---- targeting: eligible vs pauvre_only (Person 1 sensitivity D13a) ----
def test_pauvre_only_target_is_subset_of_eligible(df, cfg):
    elig = target_mask(df, cfg, "eligible")
    pauvre = target_mask(df, cfg, "pauvre_only")
    assert pauvre.sum() < elig.sum() and (pauvre <= elig).all()
    assert np.array_equal(pauvre, (poverty_gap(df, cfg) > 0) & elig)


@pytest.mark.parametrize("scenario", ["S1", "S2"])
def test_pauvre_only_run_pays_only_pauvre_and_keeps_input_unchanged(df, cfg, scenario):
    before = df.copy(deep=True)
    r = allocate(df, scenario, cfg, annual_budget=TEST_BUDGET, target="pauvre_only")
    pauvre = target_mask(df, cfg, "pauvre_only")
    assert (r.transfers[:, ~pauvre] == 0).all()
    assert r.diagnostics["n_recipients"] == int(pauvre.sum())
    assert r.diagnostics["target"] == "pauvre_only"
    assert r.account.paid_total <= TEST_BUDGET and r.account.budget_utilization > 0.99
    assert df.equals(before)                           # eligible_baseline and everything else untouched


def test_unknown_target_rejected(df, cfg):
    with pytest.raises(ValueError):
        allocate(df, "S1", cfg, annual_budget=TEST_BUDGET, target="everyone")
    with pytest.raises(ValueError):
        target_mask(df, cfg, "everyone")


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


# ---- real file (optional) ----
@needs_real
def test_real_file_reference_scale_figures():
    """Figures given to the team as budget anchors (computed by Person 2 from Person 1's file)."""
    real = load_population(REAL)
    cfg = load_scenario_config(CONFIG)
    assert weighted_annual_consumption(real) == pytest.approx(548_755_682_372.99, rel=1e-9)
    gap = poverty_gap(real, cfg)
    size = real["household_size"].to_numpy(float)
    hw = real["household_weight"].to_numpy(float)
    assert float(np.sum(gap * size * hw) * 12) == pytest.approx(1_339_631_718, rel=1e-6)


@needs_real
def test_real_file_pauvre_proxy_matches_person_1_count():
    real = load_population(REAL)
    cfg = load_scenario_config(CONFIG)
    pauvre = target_mask(real, cfg, "pauvre_only")
    assert int(pauvre.sum()) == 499                          # Person 1 (Q4): HCP Pauvre households
    assert int(((poverty_gap(real, cfg) > 0) & (real["eligible_baseline"] == 0)).sum()) == 0


@needs_real
def test_real_file_all_scenarios_at_one_percent_budget():
    real = load_population(REAL)
    cfg = load_scenario_config(CONFIG)
    budget = annual_budget_from_fraction(real, 0.01)
    s1 = allocate(real, "S1", cfg, annual_budget=budget)
    s3 = allocate(real, "S3", cfg, annual_budget=budget)
    assert s1.diagnostics["n_recipients"] == 1998 and s1.account.paid_total <= budget
    assert s3.diagnostics["n_recipients"] == 499 and s3.account.scaled is False
    assert s3.account.paid_total == pytest.approx(1_339_631_718, rel=1e-4)   # gap fully closed
    assert s3.diagnostics["unused_budget"] > 0.7 * budget                     # most budget unused by design
