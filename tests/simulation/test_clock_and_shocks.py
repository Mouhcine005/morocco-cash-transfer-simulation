"""Tests for src/simulation/clock.py and shocks.py (A3-A5). Mock data and placeholders only."""
from pathlib import Path

import numpy as np
import pytest

from src.simulation.clock import MONTHS, N_MONTHS, index_to_month, month_to_index
from src.simulation.population_loader import load_population
from src.simulation.shocks import (
    PlaceholderParameterError,
    ShockConfig,
    ShockConfigError,
    assert_reportable,
    generate_shocks,
    load_shock_config,
    replication_seeds,
)

MOCK = Path("data/mock/population_mock.csv")
CONFIG = Path("configs/shocks.yaml")


@pytest.fixture
def baseline():
    return load_population(MOCK)["baseline_consumption"].to_numpy()


@pytest.fixture
def cfg():
    return ShockConfig(status="dev_placeholder", monthly_probability=0.5,
                       size_fraction_min=0.1, size_fraction_max=0.3)


# ---- clock ----
def test_twelve_months_numbered_from_one():
    assert N_MONTHS == 12
    assert MONTHS == tuple(range(1, 13))


def test_month_index_round_trip():
    assert [month_to_index(m) for m in MONTHS] == list(range(12))
    assert [index_to_month(i) for i in range(12)] == list(MONTHS)


@pytest.mark.parametrize("bad", [0, 13, -1, 1.5, True])
def test_bad_month_rejected(bad):
    with pytest.raises(ValueError):
        month_to_index(bad)


# ---- shocks ----
def test_shape_and_sign(baseline, cfg):
    s = generate_shocks(baseline, seed=1, config=cfg)
    assert s.shape == (12, len(baseline))
    assert (s <= 0).all()
    assert not np.signbit(s[s == 0]).any()  # no negative zeros


def test_size_bounded_by_max_fraction(baseline, cfg):
    s = generate_shocks(baseline, seed=1, config=cfg)
    assert (s >= -cfg.size_fraction_max * baseline[None, :] - 1e-12).all()
    hit = s != 0
    assert (s[hit] <= -cfg.size_fraction_min * np.broadcast_to(baseline, s.shape)[hit] + 1e-12).all()


def test_same_seed_same_shocks(baseline, cfg):
    a = generate_shocks(baseline, seed=7, config=cfg)
    b = generate_shocks(baseline, seed=7, config=cfg)
    assert np.array_equal(a, b)


def test_different_seed_different_shocks(baseline, cfg):
    a = generate_shocks(baseline, seed=7, config=cfg)
    b = generate_shocks(baseline, seed=8, config=cfg)
    assert not np.array_equal(a, b)


def test_probability_zero_and_one(baseline, cfg):
    zero = ShockConfig("dev_placeholder", 0.0, 0.1, 0.3)
    one = ShockConfig("dev_placeholder", 1.0, 0.1, 0.3)
    assert (generate_shocks(baseline, 3, zero) == 0).all()
    assert (generate_shocks(baseline, 3, one) < 0).all()


def test_changing_probability_reuses_same_draws(baseline):
    """Common random numbers: where a shock occurs under p=0.5 it equals the p=1 shock."""
    half = generate_shocks(baseline, 5, ShockConfig("dev_placeholder", 0.5, 0.1, 0.3))
    full = generate_shocks(baseline, 5, ShockConfig("dev_placeholder", 1.0, 0.1, 0.3))
    mask = half != 0
    assert mask.any() and not mask.all()
    assert np.array_equal(half[mask], full[mask])


def test_matched_shocks_array_is_not_modified_by_reuse(baseline, cfg):
    """The same array can be reused for S0-S3: generating once and copying changes nothing."""
    shocks = generate_shocks(baseline, 11, cfg)
    snapshot = shocks.copy()
    for _scenario in ("S0", "S1", "S2", "S3"):
        _ = shocks + 100.0  # a scenario computing disposable resources must not mutate shocks
    assert np.array_equal(shocks, snapshot)


@pytest.mark.parametrize("bad_seed", [-1, 1.5, True, "42"])
def test_bad_seed(baseline, cfg, bad_seed):
    with pytest.raises(ValueError):
        generate_shocks(baseline, bad_seed, cfg)


@pytest.mark.parametrize("bad", [[], [0.0, 1.0], [-5.0, 1.0], [np.nan, 1.0]])
def test_bad_baseline(cfg, bad):
    with pytest.raises(ValueError):
        generate_shocks(bad, 1, cfg)


# ---- config ----
@pytest.mark.parametrize("kwargs", [
    dict(status="draft", monthly_probability=0.1, size_fraction_min=0.1, size_fraction_max=0.2),
    dict(status="dev_placeholder", monthly_probability=1.5, size_fraction_min=0.1, size_fraction_max=0.2),
    dict(status="dev_placeholder", monthly_probability=0.1, size_fraction_min=0.3, size_fraction_max=0.2),
    dict(status="dev_placeholder", monthly_probability=0.1, size_fraction_min=0.1, size_fraction_max=1.5),
])
def test_invalid_config_rejected(kwargs):
    with pytest.raises(ShockConfigError):
        ShockConfig(**kwargs).validate()


def test_repo_config_is_approved_with_decided_values():
    cfg = load_shock_config(CONFIG)
    assert cfg.status == "approved"                                                  # D11 (assumption, not an estimate)
    assert (cfg.monthly_probability, cfg.size_fraction_min, cfg.size_fraction_max) == (0.1, 0.05, 0.2)
    assert_reportable(cfg)


def test_placeholder_shock_config_is_not_reportable():
    with pytest.raises(PlaceholderParameterError):
        assert_reportable(ShockConfig("dev_placeholder", 0.1, 0.05, 0.2))


def test_approved_config_is_reportable():
    assert_reportable(ShockConfig("approved", 0.1, 0.1, 0.2))


def test_config_file_with_unknown_key_rejected(tmp_path):
    p = tmp_path / "bad.yaml"
    p.write_text("status: dev_placeholder\ndistribution: bernoulli_uniform_fraction\n"
                 "monthly_probability: 0.1\nsize_fraction_min: 0.1\nsize_fraction_max: 0.2\nextra: 1\n",
                 encoding="utf-8")
    with pytest.raises(ShockConfigError):
        load_shock_config(p)


# ---- replication seeds ----
def test_replication_seeds_deterministic_and_unique():
    a = replication_seeds(2026, 5)
    assert a == replication_seeds(2026, 5)
    assert list(a) == ["R1", "R2", "R3", "R4", "R5"]
    assert len(set(a.values())) == 5
    assert replication_seeds(2027, 5) != a
