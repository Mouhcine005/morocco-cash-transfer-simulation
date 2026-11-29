"""Reproducible household economic shocks (tasks A4, A5).

Shock process (design choice of Person 2; parameters are PENDING decision D11):
  for each household and month, with probability `monthly_probability` a shock occurs;
  its size is a fraction ~ Uniform(size_fraction_min, size_fraction_max) of the
  household's baseline_consumption.
  shock (MAD per month) = -(fraction * baseline_consumption)  -> zero or negative.

Parameter values come from configs/shocks.yaml. While status == "dev_placeholder" they are
arbitrary and must never be reported as estimates (see assert_reportable).

Matched shocks (A5): call generate_shocks ONCE per replication and reuse the array for
S0, S1, S2 and S3. Row order of the population is part of the input.

Common random numbers: exactly two uniform draws per household-month are made whatever the
parameter values are, so sensitivity runs that change the parameters reuse the same draws.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import yaml

from src.simulation.clock import N_MONTHS

DISTRIBUTION = "bernoulli_uniform_fraction"
ALLOWED_STATUS = {"dev_placeholder", "approved"}
_REQUIRED_KEYS = {
    "status", "distribution", "monthly_probability", "size_fraction_min", "size_fraction_max",
}


class ShockConfigError(ValueError):
    """Invalid shock configuration."""


class PlaceholderParameterError(RuntimeError):
    """Raised when placeholder parameters would be used for a reported run."""


@dataclass(frozen=True)
class ShockConfig:
    status: str
    monthly_probability: float
    size_fraction_min: float
    size_fraction_max: float
    distribution: str = DISTRIBUTION

    def validate(self) -> None:
        if self.status not in ALLOWED_STATUS:
            raise ShockConfigError(f"status must be one of {sorted(ALLOWED_STATUS)}, got {self.status!r}")
        if self.distribution != DISTRIBUTION:
            raise ShockConfigError(f"unsupported distribution {self.distribution!r}")
        if not 0.0 <= self.monthly_probability <= 1.0:
            raise ShockConfigError("monthly_probability must be in [0, 1]")
        if not 0.0 <= self.size_fraction_min <= self.size_fraction_max <= 1.0:
            raise ShockConfigError("need 0 <= size_fraction_min <= size_fraction_max <= 1")

    def as_dict(self) -> dict:
        """For run_metadata.json."""
        return asdict(self)


def load_shock_config(path: str | Path) -> ShockConfig:
    """Read and validate configs/shocks.yaml."""
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ShockConfigError(f"{path}: expected a mapping at top level")
    missing = _REQUIRED_KEYS - raw.keys()
    unknown = raw.keys() - _REQUIRED_KEYS
    if missing:
        raise ShockConfigError(f"{path}: missing keys {sorted(missing)}")
    if unknown:
        raise ShockConfigError(f"{path}: unknown keys {sorted(unknown)}")
    cfg = ShockConfig(
        status=raw["status"],
        distribution=raw["distribution"],
        monthly_probability=float(raw["monthly_probability"]),
        size_fraction_min=float(raw["size_fraction_min"]),
        size_fraction_max=float(raw["size_fraction_max"]),
    )
    cfg.validate()
    return cfg


def assert_reportable(config: ShockConfig) -> None:
    """Call before any run whose results will be reported."""
    if config.status != "approved":
        raise PlaceholderParameterError(
            f"shock parameters have status {config.status!r}; results are not reportable"
        )


def generate_shocks(baseline_consumption, seed: int, config: ShockConfig,
                    n_months: int = N_MONTHS) -> np.ndarray:
    """Return shocks, shape (n_months, n_households), MAD per month, all <= 0.

    Row i is month i+1 (see clock.py); columns follow the order of baseline_consumption.
    """
    config.validate()
    if isinstance(seed, bool) or not isinstance(seed, (int, np.integer)) or seed < 0:
        raise ValueError(f"seed must be a non-negative integer, got {seed!r}")
    base = np.asarray(baseline_consumption, dtype=float)
    if base.ndim != 1 or base.size == 0:
        raise ValueError("baseline_consumption must be a non-empty 1-D sequence")
    if not np.isfinite(base).all() or (base <= 0).any():
        raise ValueError("baseline_consumption must be finite and > 0")

    rng = np.random.default_rng(int(seed))
    u_hit = rng.random((n_months, base.size))
    u_size = rng.random((n_months, base.size))
    hit = u_hit < config.monthly_probability
    fraction = config.size_fraction_min + (config.size_fraction_max - config.size_fraction_min) * u_size
    return np.where(hit, -fraction * base[None, :], 0.0)


def replication_seeds(base_seed: int, n_replications: int) -> dict[str, int]:
    """Deterministic seeds per replication: {'R1': seed, 'R2': seed, ...}. Record them in run_metadata."""
    if n_replications < 1:
        raise ValueError("n_replications must be >= 1")
    states = np.random.SeedSequence(int(base_seed)).generate_state(n_replications)
    return {f"R{i + 1}": int(s) for i, s in enumerate(states)}
