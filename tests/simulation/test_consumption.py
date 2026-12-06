"""Tests for src/simulation/consumption.py (A11). Mock data and placeholders only.

Amounts and shares below are TEST INPUTS, not policy parameters.
"""
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from src.simulation.consumption import (
    ConsumptionConfigError,
    ConsumptionShareNotSetError,
    assert_reportable,
    compute_outcomes,
    consumption_outcome,
    consumption_scalar,
    disposable_resources,
    load_consumption_config,
    resolve_share,
)
from src.simulation.population_loader import load_population
from src.simulation.scenarios import allocate, annual_budget_from_fraction, load_scenario_config
from src.simulation.shocks import PlaceholderParameterError, ShockConfig, generate_shocks

MOCK = Path("data/mock/population_mock.csv")
CONFIG = Path("configs/consumption.yaml")
SCENARIOS = Path("configs/scenarios.yaml")


@pytest.fixture
def cfg():
    """Pre-approval placeholder state (share pending); the repo file itself is approved since 2026-12-06."""
    return replace(load_consumption_config(CONFIG), status="dev_placeholder", transfer_consumption_share=None)


@pytest.fixture
def df():
    return load_population(MOCK)


# ---- the rule ----
def test_floor_at_zero_after_large_shock():
    out = consumption_outcome(np.array([100.0]), np.array([[-500.0]]), np.array([[50.0]]), 0.5)
    assert out[0, 0] == 0.0


def test_value_without_floor():
    out = consumption_outcome(np.array([100.0]), np.array([[0.0]]), np.array([[50.0]]), 0.5)
    assert out[0, 0] == pytest.approx(125.0)


def test_full_share_equals_disposable_when_floor_not_binding():
    b = np.array([1000.0, 2000.0])
    shocks = np.array([[-100.0, 0.0], [0.0, -50.0]])
    transfers = np.array([[30.0, 0.0], [0.0, 40.0]])
    assert np.allclose(consumption_outcome(b, shocks, transfers, 1.0), disposable_resources(b, shocks, transfers))


def test_zero_share_ignores_transfers():
    b = np.array([1000.0, 2000.0])
    shocks = np.zeros((3, 2))
    with_t = consumption_outcome(b, shocks, np.full((3, 2), 77.0), 0.0)
    without_t = consumption_outcome(b, shocks, np.zeros((3, 2)), 0.0)
    assert np.array_equal(with_t, without_t)


def test_transfer_effect_is_share_times_transfer():
    b = np.array([1000.0])
    shocks = np.array([[-200.0]])
    for share in (0.0, 0.3, 0.8, 1.0):
        with_t = consumption_outcome(b, shocks, np.array([[100.0]]), share)
        without_t = consumption_outcome(b, shocks, np.array([[0.0]]), share)
        assert (with_t - without_t)[0, 0] == pytest.approx(share * 100.0)


def test_positive_shocks_are_allowed():
    out = consumption_outcome(np.array([100.0]), np.array([[40.0]]), np.array([[0.0]]), 0.5)
    assert out[0, 0] == pytest.approx(140.0)


def test_disposable_follows_person_1_convention_and_can_be_negative():
    d = disposable_resources(np.array([100.0]), np.array([[-500.0]]), np.array([[50.0]]))
    assert d[0, 0] == pytest.approx(-350.0)


def test_consumption_never_negative_and_monotone_in_transfer():
    rng = np.random.default_rng(0)
    b = rng.uniform(500, 3000, 30)
    shocks = rng.uniform(-3000, 500, (12, 30))
    t_low = rng.uniform(0, 100, (12, 30))
    t_high = t_low + rng.uniform(0, 100, (12, 30))
    low = consumption_outcome(b, shocks, t_low, 0.6)
    high = consumption_outcome(b, shocks, t_high, 0.6)
    assert (low >= 0).all() and (high >= low - 1e-12).all()


# ---- validation ----
@pytest.mark.parametrize("bad", [-0.1, 1.1, float("nan"), float("inf"), True, "0.5", None])
def test_bad_share_rejected(bad):
    with pytest.raises(ValueError):
        consumption_outcome(np.array([100.0]), np.zeros((1, 1)), np.zeros((1, 1)), bad)


def test_bad_arrays_rejected():
    b, z = np.array([100.0, 200.0]), np.zeros((12, 2))
    with pytest.raises(ValueError):
        consumption_outcome(b, z, np.zeros((12, 3)), 0.5)          # shape mismatch
    with pytest.raises(ValueError):
        consumption_outcome(b, z, -np.ones((12, 2)), 0.5)          # negative transfers
    with pytest.raises(ValueError):
        consumption_outcome(np.array([0.0, 200.0]), z, z, 0.5)     # baseline must be > 0
    nan = z.copy(); nan[0, 0] = np.nan
    with pytest.raises(ValueError):
        consumption_outcome(b, nan, z, 0.5)
    with pytest.raises(ValueError):
        consumption_outcome(b, z[0], z[0], 0.5)                    # not 2-D


# ---- config ----
def test_repo_config_is_approved_with_decided_share():
    repo = load_consumption_config(CONFIG)
    assert repo.status == "approved" and repo.transfer_consumption_share == 0.75   # D11
    assert repo.dev_grid == (0.5, 0.75, 1.0)
    assert_reportable(repo)


def test_placeholder_state_is_not_reportable(cfg):
    assert cfg.status == "dev_placeholder" and cfg.transfer_consumption_share is None
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(cfg)


def test_approved_config_with_share_is_reportable(cfg):
    assert_reportable(replace(cfg, status="approved", transfer_consumption_share=0.5))
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(replace(cfg, status="approved"))           # share still null


def test_no_silent_default_share(cfg):
    with pytest.raises(ConsumptionShareNotSetError):
        resolve_share(cfg)
    assert resolve_share(cfg, 0.4) == 0.4
    assert resolve_share(replace(cfg, transfer_consumption_share=0.9)) == 0.9
    assert resolve_share(replace(cfg, transfer_consumption_share=0.9), 0.2) == 0.2   # explicit wins


@pytest.mark.parametrize("kwargs", [
    dict(status="draft", transfer_consumption_share=None, dev_grid=()),
    dict(status="dev_placeholder", transfer_consumption_share=1.5, dev_grid=()),
    dict(status="dev_placeholder", transfer_consumption_share=None, dev_grid=(0.5, -1)),
])
def test_invalid_config_rejected(kwargs):
    from src.simulation.consumption import ConsumptionConfig
    with pytest.raises(ConsumptionConfigError):
        ConsumptionConfig(**kwargs).validate()


def test_config_unknown_key_rejected(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text(CONFIG.read_text(encoding="utf-8") + "extra: 1\n", encoding="utf-8")
    with pytest.raises(ConsumptionConfigError):
        load_consumption_config(p)


# ---- integration with allocation and shocks (mock) ----
def test_compute_outcomes_end_to_end_on_mock(df, cfg):
    scn = load_scenario_config(SCENARIOS)
    budget = annual_budget_from_fraction(df, 0.01)
    shock_cfg = ShockConfig("dev_placeholder", 0.3, 0.1, 0.4)
    shocks = generate_shocks(df["baseline_consumption"], seed=5, config=shock_cfg)   # same shocks for all
    results = {s: allocate(df, s, scn, annual_budget=budget if s != "S0" else None) for s in ("S0", "S1", "S2", "S3")}
    out = {s: compute_outcomes(df, shocks, r.transfers, cfg, share=0.75) for s, r in results.items()}
    baseline = df["baseline_consumption"].to_numpy()
    factor = df["equivalence_factor"].to_numpy()
    for s, o in out.items():
        assert o.consumption_outcome.shape == (12, len(df)) and (o.consumption_outcome >= 0).all()
        assert np.allclose(o.disposable_resources, baseline[None, :] + shocks + results[s].transfers)
        assert np.allclose(o.equiv_consumption_outcome, o.consumption_outcome / factor[None, :])
        # with the SAME shocks, a transfer scenario never lowers anyone's consumption versus S0
        assert (o.consumption_outcome >= out["S0"].consumption_outcome - 1e-9).all()
    s1 = out["S1"].consumption_outcome - out["S0"].consumption_outcome
    assert s1.sum() > 0                                   # transfers do raise consumption somewhere


def test_compute_outcomes_requires_explicit_share_while_pending(df, cfg):
    z = np.zeros((12, len(df)))
    with pytest.raises(ConsumptionShareNotSetError):
        compute_outcomes(df, z, z, cfg)


def test_scalar_rule_equals_vectorized_rule():
    """The Mesa agents use consumption_scalar: it must give exactly the vectorized result."""
    rng = np.random.default_rng(3)
    b = rng.uniform(300, 4000, 25)
    shocks = rng.uniform(-4000, 800, (12, 25))
    transfers = rng.uniform(0, 300, (12, 25)) * rng.integers(0, 2, (12, 25))
    for share in (0.0, 0.5, 0.75, 1.0):
        vec = consumption_outcome(b, shocks, transfers, share)
        sca = np.array([[consumption_scalar(b[i], shocks[m, i], transfers[m, i], share)
                         for i in range(25)] for m in range(12)])
        assert np.array_equal(vec, sca)
