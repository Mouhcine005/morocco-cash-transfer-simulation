"""Tests for src/simulation/budget.py (A10). Arbitrary amounts below are test inputs only."""
import numpy as np
import pytest

from src.simulation.budget import (
    BudgetError,
    enforce_budget,
    floor_to_cent,
    weighted_cost,
)


@pytest.fixture
def weights():
    return np.array([100.0, 200.0, 300.0, 400.0])


def equal_schedule(amount, n_households=4, n_months=12):
    return np.full((n_months, n_households), float(amount))


def test_floor_to_cent_examples():
    assert floor_to_cent(1.239) == pytest.approx(1.23)
    assert floor_to_cent(1.23) == pytest.approx(1.23)
    assert floor_to_cent(0.29) == pytest.approx(0.29)
    assert floor_to_cent(0.0) == 0.0


def test_weighted_cost(weights):
    # 12 months x 10 MAD x (100+200+300+400)
    assert weighted_cost(equal_schedule(10), weights) == pytest.approx(12 * 10 * 1000)


def test_no_scaling_when_under_budget(weights):
    intended = equal_schedule(10)  # cost 120_000
    paid, acc = enforce_budget(intended, weights, 200_000)
    assert not acc.scaled and acc.scale_factor == 1.0
    assert np.array_equal(paid, intended)
    assert acc.paid_total == pytest.approx(120_000)
    assert acc.budget_utilization == pytest.approx(0.6)
    assert acc.unmet_allocation == pytest.approx(0.0, abs=1e-6)


def test_exactly_at_budget_is_not_scaled(weights):
    paid, acc = enforce_budget(equal_schedule(10), weights, 120_000)
    assert not acc.scaled
    assert acc.paid_total <= 120_000 * (1 + 1e-9)


def test_scaling_when_over_budget(weights):
    intended = equal_schedule(10)  # cost 120_000
    paid, acc = enforce_budget(intended, weights, 60_000)
    assert acc.scaled and acc.scale_factor == pytest.approx(0.5)
    assert acc.paid_total <= 60_000
    assert acc.budget_utilization > 0.999  # only cent-rounding loss
    assert acc.unmet_allocation == pytest.approx(acc.intended_total - acc.paid_total)
    assert acc.unmet_allocation >= 59_000


def test_paid_never_above_intended_and_in_cents(weights):
    rng = np.random.default_rng(0)
    intended = rng.uniform(0, 500, (12, 4))
    paid, _ = enforce_budget(intended, weights, 1_000_000)
    assert (paid <= intended + 1e-12).all()
    assert np.allclose(paid * 100, np.round(paid * 100), atol=1e-6)


def test_budget_uses_weights_not_raw_sample_sum():
    """Person 1 D15: sample sum is under budget but the weighted cost is over -> must scale."""
    weights = np.array([1_000.0, 1_000.0])
    intended = equal_schedule(10, n_households=2)  # raw sample sum = 240, weighted = 240_000
    paid, acc = enforce_budget(intended, weights, 100_000)
    assert 240 < 100_000  # raw sample sum would wrongly look fine
    assert acc.scaled and acc.paid_total <= 100_000
    assert acc.paid_total_sample < 240


def test_zero_intended_pays_zero(weights):
    paid, acc = enforce_budget(np.zeros((12, 4)), weights, 1_000)
    assert (paid == 0).all()
    assert acc.paid_total == 0 and acc.budget_utilization == 0 and not acc.scaled


def test_random_trials_never_exceed_budget():
    rng = np.random.default_rng(123)
    for _ in range(300):
        n = int(rng.integers(1, 50))
        w = rng.uniform(1, 5_000, n)
        intended = rng.uniform(0, 800, (12, n)) * rng.integers(0, 2, (12, n))
        budget = float(rng.uniform(1, 5_000_000))
        paid, acc = enforce_budget(intended, w, budget)
        assert weighted_cost(paid, w) <= budget * (1 + 1e-9)
        assert acc.paid_total <= budget * (1 + 1e-9)
        assert acc.paid_total + acc.unmet_allocation == pytest.approx(acc.intended_total, rel=1e-9, abs=1e-6)


def test_account_as_dict_has_audit_fields(weights):
    _, acc = enforce_budget(equal_schedule(10), weights, 60_000)
    d = acc.as_dict()
    for key in ("annual_budget", "intended_total", "paid_total", "paid_total_sample",
                "unmet_allocation", "budget_utilization", "scale_factor", "scaled", "rule", "basis"):
        assert key in d
    assert d["rule"] == "proportional" and "weighted" in d["basis"]


def test_prioritisation_rule_not_implemented(weights):
    with pytest.raises(NotImplementedError):
        enforce_budget(equal_schedule(10), weights, 60_000, rule="prioritisation")


@pytest.mark.parametrize("bad_budget", [0, -5, float("nan"), float("inf")])
def test_bad_budget(weights, bad_budget):
    with pytest.raises(BudgetError):
        enforce_budget(equal_schedule(10), weights, bad_budget)


def test_bad_inputs(weights):
    with pytest.raises(BudgetError):
        enforce_budget(-equal_schedule(10), weights, 1_000)          # negative transfers
    nan = equal_schedule(10); nan[0, 0] = np.nan
    with pytest.raises(BudgetError):
        enforce_budget(nan, weights, 1_000)                           # NaN
    with pytest.raises(BudgetError):
        enforce_budget(equal_schedule(10), weights[:3], 1_000)        # weight/column mismatch
    with pytest.raises(BudgetError):
        enforce_budget(equal_schedule(10), np.array([1, 2, 0, 4.0]), 1_000)  # zero weight
    with pytest.raises(BudgetError):
        enforce_budget(np.zeros(12), weights, 1_000)                  # not 2-D


def test_with_mock_population():
    from src.simulation.population_loader import load_population
    df = load_population("data/mock/population_mock.csv")
    eligible = df["eligible_baseline"].to_numpy() == 1
    intended = np.tile(np.where(eligible, 100.0, 0.0), (12, 1))
    full_cost = weighted_cost(intended, df["household_weight"])
    paid, acc = enforce_budget(intended, df["household_weight"], full_cost / 2)
    assert acc.scaled and acc.paid_total <= full_cost / 2
    assert (paid[:, ~eligible] == 0).all()
