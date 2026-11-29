"""Scenario allocation rules S0-S3 (tasks A6-A9) with placeholder policy choices.

Everything policy-related here is a labelled PLACEHOLDER (decisions D9, D10 pending); see
configs/scenarios.yaml. Mechanics implemented:
  * S0: no transfer.
  * S1/S2/S3: the annual budget is split among baseline-eligible households in proportion to a
    relative weight (S1: 1; S2: household size; S3: baseline poverty gap), paid in equal monthly
    installments, then passed through budget.enforce_budget (no hidden overrun).
  * Budget basis: weighted national cost, as required by Person 1 (D15).
Eligibility is read from `eligible_baseline` and never changed (fixed for 12 months).
There is NO silent fallback: if nobody would receive anything, AllocationError is raised.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.simulation.budget import BudgetAccount, enforce_budget
from src.simulation.clock import N_MONTHS
from src.simulation.shocks import PlaceholderParameterError

SCENARIO_IDS = ("S0", "S1", "S2", "S3")
ALLOWED_STATUS = {"dev_placeholder", "approved"}
IMPLEMENTED = {
    "allocation_mode": {"budget_split"},
    "payment_schedule": {"equal_monthly"},
    "overrun_rule": {"proportional"},
    "s2_formula": {"size_proportional"},
    "s3_formula": {"total_shortfall", "per_person_gap"},
    "s3_zero_gap": {"no_transfer"},
}
_TOP_KEYS = {"status", "annual_budget_mad", "allocation_mode", "payment_schedule",
             "overrun_rule", "s2", "s3", "poverty_line_annual_mad"}


class ScenarioConfigError(ValueError):
    """Invalid scenario configuration."""


class BudgetNotSetError(RuntimeError):
    """The annual budget is pending (D9): pass it explicitly for development runs."""


class AllocationError(ValueError):
    """The allocation rule cannot produce any transfer (no silent fallback)."""


@dataclass(frozen=True)
class ScenarioConfig:
    status: str
    annual_budget_mad: float | None
    poverty_line_annual_mad: dict
    allocation_mode: str = "budget_split"
    payment_schedule: str = "equal_monthly"
    overrun_rule: str = "proportional"
    s2_formula: str = "size_proportional"
    s3_formula: str = "total_shortfall"
    s3_zero_gap: str = "no_transfer"

    def validate(self) -> None:
        if self.status not in ALLOWED_STATUS:
            raise ScenarioConfigError(f"status must be one of {sorted(ALLOWED_STATUS)}")
        for field, allowed in IMPLEMENTED.items():
            value = getattr(self, field)
            if value not in allowed:
                raise ScenarioConfigError(
                    f"{field}={value!r} is not implemented (pending decision); allowed: {sorted(allowed)}"
                )
        if self.annual_budget_mad is not None and not self.annual_budget_mad > 0:
            raise ScenarioConfigError("annual_budget_mad must be null or > 0")
        lines = self.poverty_line_annual_mad
        if set(lines) != {"urbain", "rural"} or not all(v > 0 for v in lines.values()):
            raise ScenarioConfigError("poverty_line_annual_mad needs positive 'urbain' and 'rural'")

    def as_dict(self) -> dict:
        """For run_metadata.json."""
        return asdict(self)


def load_scenario_config(path: str | Path) -> ScenarioConfig:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        raise ScenarioConfigError(f"{path}: expected a mapping at top level")
    if raw.keys() != _TOP_KEYS:
        raise ScenarioConfigError(
            f"{path}: keys differ; missing {sorted(_TOP_KEYS - raw.keys())}, unknown {sorted(raw.keys() - _TOP_KEYS)}"
        )
    s2, s3 = raw["s2"], raw["s3"]
    if not isinstance(s2, dict) or s2.keys() != {"formula"}:
        raise ScenarioConfigError("s2 must contain exactly: formula")
    if not isinstance(s3, dict) or s3.keys() != {"formula", "zero_gap_households"}:
        raise ScenarioConfigError("s3 must contain exactly: formula, zero_gap_households")
    budget = raw["annual_budget_mad"]
    cfg = ScenarioConfig(
        status=raw["status"],
        annual_budget_mad=None if budget is None else float(budget),
        poverty_line_annual_mad={k: float(v) for k, v in raw["poverty_line_annual_mad"].items()},
        allocation_mode=raw["allocation_mode"],
        payment_schedule=raw["payment_schedule"],
        overrun_rule=raw["overrun_rule"],
        s2_formula=s2["formula"],
        s3_formula=s3["formula"],
        s3_zero_gap=s3["zero_gap_households"],
    )
    cfg.validate()
    return cfg


def assert_reportable(config: ScenarioConfig) -> None:
    """Call before any run whose results will be reported."""
    if config.status != "approved" or config.annual_budget_mad is None:
        raise PlaceholderParameterError(
            "scenario configuration is not approved (status or budget still pending); results are not reportable"
        )


def poverty_line_monthly(df: pd.DataFrame, config: ScenarioConfig) -> np.ndarray:
    """Monthly line per household (MAD per person per month) = annual line / 12, by urban_rural."""
    annual = df["urban_rural"].map(config.poverty_line_annual_mad)
    if annual.isna().any():
        raise AllocationError("urban_rural has values without a poverty line")
    return annual.to_numpy(dtype=float) / 12.0


def allocation_weights(df: pd.DataFrame, scenario_id: str, config: ScenarioConfig) -> np.ndarray:
    """Relative allocation weight per household (>= 0). Non-eligible households get 0."""
    eligible = (df["eligible_baseline"].to_numpy() == 1).astype(float)
    if scenario_id == "S1":
        return eligible
    if scenario_id == "S2":
        return eligible * df["household_size"].to_numpy(dtype=float)
    if scenario_id == "S3":
        gap = np.clip(poverty_line_monthly(df, config) - df["equiv_consumption"].to_numpy(dtype=float), 0.0, None)
        if config.s3_formula == "per_person_gap":
            return eligible * gap
        return eligible * gap * df["household_size"].to_numpy(dtype=float)
    raise ValueError(f"no allocation weights for scenario {scenario_id!r} (S0 pays nothing; known: {SCENARIO_IDS})")


@dataclass(frozen=True)
class AllocationResult:
    scenario_id: str
    transfers: np.ndarray            # (n_months, n_households), MAD per month, paid
    account: BudgetAccount | None    # None for S0
    diagnostics: dict


def _diagnostics(df: pd.DataFrame, transfers: np.ndarray) -> dict:
    eligible = df["eligible_baseline"].to_numpy() == 1
    recipient = transfers.sum(axis=0) > 0
    hw = df["household_weight"].to_numpy(dtype=float)
    return {
        "n_households": int(len(df)),
        "n_eligible": int(eligible.sum()),
        "n_recipients": int(recipient.sum()),
        "n_eligible_without_transfer": int((eligible & ~recipient).sum()),
        "n_recipients_not_eligible": int((recipient & ~eligible).sum()),
        "weighted_eligible": float(hw[eligible].sum()),
        "weighted_recipients": float(hw[recipient].sum()),
    }


def allocate(df: pd.DataFrame, scenario_id: str, config: ScenarioConfig,
             annual_budget: float | None = None, n_months: int = N_MONTHS) -> AllocationResult:
    """Paid monthly transfers for one scenario. `annual_budget` overrides the config (dev runs)."""
    if scenario_id not in SCENARIO_IDS:
        raise ValueError(f"unknown scenario {scenario_id!r}; known: {SCENARIO_IDS}")
    n = len(df)
    if scenario_id == "S0":
        zeros = np.zeros((n_months, n))
        return AllocationResult("S0", zeros, None, _diagnostics(df, zeros))

    budget = annual_budget if annual_budget is not None else config.annual_budget_mad
    if budget is None:
        raise BudgetNotSetError(
            "annual budget is pending (D9): pass annual_budget=... explicitly for a development run"
        )
    weights = allocation_weights(df, scenario_id, config)
    hw = df["household_weight"].to_numpy(dtype=float)
    total_weight = float(np.sum(weights * hw))
    if total_weight <= 0:
        raise AllocationError(
            f"{scenario_id}: no household has a positive allocation weight; "
            "no silent fallback (see open question Q2 in docs/model_assumptions.md)"
        )
    annual_per_household = budget * weights / total_weight        # MAD per household per year
    intended = np.tile(annual_per_household / n_months, (n_months, 1))  # equal monthly installments
    paid, account = enforce_budget(intended, hw, budget, rule=config.overrun_rule)
    return AllocationResult(scenario_id, paid, account, _diagnostics(df, paid))
