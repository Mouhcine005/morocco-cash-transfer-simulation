"""Household consumption response (task A11). Decision D11 is PENDING: everything here is a placeholder.

Placeholder rule (design choice of Person 2):
    consumption_outcome = max(0, baseline_consumption + economic_shock + share * transfer_amount)
  * `share` = transfer_consumption_share: fraction of each transfer consumed in the month it is paid.
    A transfer is never assumed to pass through one-for-one by default (Master Document);
    share = 1.0 only appears as an upper-bound sensitivity.
  * Shocks reduce consumption one-for-one: no savings buffer, credit or smoothing (assumption).
  * The floor at 0 follows Person 1's contract (consumption_outcome >= 0).
Person 1's convention is unaffected by `share`:
    disposable_resources = baseline_consumption + economic_shock + transfer_amount
All amounts are MAD per month; arrays are (n_months, n_households); baseline is (n_households,).
Rounding to the cent is done by the runner when exporting.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.simulation.shocks import PlaceholderParameterError

ALLOWED_STATUS = {"dev_placeholder", "approved"}
_KEYS = {"status", "transfer_consumption_share", "transfer_consumption_share_dev_grid"}


class ConsumptionConfigError(ValueError):
    """Invalid consumption configuration."""


class ConsumptionShareNotSetError(RuntimeError):
    """The transfer consumption share is pending (D11): pass it explicitly for development runs."""


@dataclass(frozen=True)
class ConsumptionConfig:
    status: str
    transfer_consumption_share: float | None
    dev_grid: tuple = ()

    def validate(self) -> None:
        if self.status not in ALLOWED_STATUS:
            raise ConsumptionConfigError(f"status must be one of {sorted(ALLOWED_STATUS)}")
        if self.transfer_consumption_share is not None:
            _check_share(self.transfer_consumption_share, ConsumptionConfigError)
        for value in self.dev_grid:
            _check_share(value, ConsumptionConfigError)

    def as_dict(self) -> dict:
        """For run_metadata.json."""
        return asdict(self)


def _check_share(share, error=ValueError) -> float:
    if isinstance(share, bool) or not isinstance(share, (int, float, np.floating, np.integer)):
        raise error(f"share must be a number in [0, 1], got {share!r}")
    if not np.isfinite(share) or not 0.0 <= share <= 1.0:
        raise error(f"share must be in [0, 1], got {share!r}")
    return float(share)


def load_consumption_config(path: str | Path) -> ConsumptionConfig:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict) or raw.keys() != _KEYS:
        raise ConsumptionConfigError(f"{path}: keys must be exactly {sorted(_KEYS)}")
    grid = raw["transfer_consumption_share_dev_grid"]
    if not isinstance(grid, list):
        raise ConsumptionConfigError("transfer_consumption_share_dev_grid must be a list")
    share = raw["transfer_consumption_share"]
    cfg = ConsumptionConfig(
        status=raw["status"],
        transfer_consumption_share=None if share is None else share,
        dev_grid=tuple(grid),
    )
    cfg.validate()
    return cfg


def assert_reportable(config: ConsumptionConfig) -> None:
    """Call before any run whose results will be reported."""
    if config.status != "approved" or config.transfer_consumption_share is None:
        raise PlaceholderParameterError(
            "consumption configuration is not approved (status or share still pending); results are not reportable"
        )


def resolve_share(config: ConsumptionConfig, share: float | None = None) -> float:
    """Explicit share (dev runs) wins; otherwise the config value; otherwise an error (no silent default)."""
    chosen = share if share is not None else config.transfer_consumption_share
    if chosen is None:
        raise ConsumptionShareNotSetError(
            "transfer consumption share is pending (D11): pass share=... explicitly for a development run"
        )
    return _check_share(chosen)


def _prepare(baseline, shocks, transfers):
    b = np.asarray(baseline, dtype=float)
    s = np.asarray(shocks, dtype=float)
    t = np.asarray(transfers, dtype=float)
    if b.ndim != 1 or s.ndim != 2 or s.shape != t.shape or s.shape[1] != b.shape[0]:
        raise ValueError("need baseline (n,), shocks and transfers both (n_months, n)")
    if not (np.isfinite(b).all() and np.isfinite(s).all() and np.isfinite(t).all()):
        raise ValueError("inputs must be finite")
    if (b <= 0).any() or (t < 0).any():
        raise ValueError("baseline must be > 0 and transfers >= 0")
    return b, s, t


def disposable_resources(baseline, shocks, transfers) -> np.ndarray:
    """Person 1 convention: baseline + shock + transfer (can be negative after a large shock)."""
    b, s, t = _prepare(baseline, shocks, transfers)
    return b[None, :] + s + t


def consumption_scalar(baseline: float, shock: float, transfer: float, share: float) -> float:
    """Same rule for ONE household-month (used by the Mesa household agents). No validation:
    the caller validates once (see compute_outcomes / the model). A test checks it equals
    consumption_outcome on random inputs."""
    return max(0.0, baseline + shock + share * transfer)


def consumption_outcome(baseline, shocks, transfers, share: float) -> np.ndarray:
    """max(0, baseline + shock + share * transfer), shape (n_months, n_households)."""
    b, s, t = _prepare(baseline, shocks, transfers)
    share = _check_share(share)
    return np.maximum(0.0, b[None, :] + s + share * t)


@dataclass(frozen=True)
class Outcomes:
    disposable_resources: np.ndarray
    consumption_outcome: np.ndarray
    equiv_consumption_outcome: np.ndarray
    share: float


def compute_outcomes(df: pd.DataFrame, shocks, transfers, config: ConsumptionConfig,
                     share: float | None = None) -> Outcomes:
    """All household outcomes for one scenario in one replication (MAD per month)."""
    chosen = resolve_share(config, share)
    baseline = df["baseline_consumption"].to_numpy(dtype=float)
    factor = df["equivalence_factor"].to_numpy(dtype=float)
    cons = consumption_outcome(baseline, shocks, transfers, chosen)
    return Outcomes(
        disposable_resources=disposable_resources(baseline, shocks, transfers),
        consumption_outcome=cons,
        equiv_consumption_outcome=cons / factor[None, :],
        share=chosen,
    )
