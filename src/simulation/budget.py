"""Common-budget accounting and enforcement (task A10).

This module is policy-neutral: it takes INTENDED monthly transfers (any schedule, any formula)
and guarantees that PAID transfers never exceed the common annual budget.

Conventions (Person 1, D15/D17; Master section 5):
  * Budget basis: weighted national cost = sum over households and months of
    transfer * household_weight, in MAD per year (the horizon is 12 months).
  * Transfers are in MAD per month and rounded DOWN to the cent, so rounding can only reduce
    spending and can never push the weighted total over the budget.
  * Overrun rule: PLACEHOLDER = proportional scaling with one common factor (decision D9 is
    pending). A prioritisation rule is NOT implemented.
S0 (no transfer) does not use this module: its transfers are zero by definition.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import numpy as np

BASIS = "weighted_national_MAD_per_year"
IMPLEMENTED_RULES = ("proportional",)
_REL_TOL = 1e-9  # float tolerance when comparing sums of millions of MAD


class BudgetError(ValueError):
    """Invalid budget or transfer input."""


class BudgetOverrunError(RuntimeError):
    """Paid transfers exceed the annual budget. Must never happen silently."""


@dataclass(frozen=True)
class BudgetAccount:
    """Budget record for one scenario in one replication (goes into run_metadata.json)."""
    annual_budget: float
    intended_total: float        # weighted MAD per year, before scaling and rounding
    paid_total: float            # weighted MAD per year, what is actually paid
    paid_total_sample: float     # raw sum over sample households (unweighted), MAD per year
    unmet_allocation: float      # intended_total - paid_total (scaling + rounding loss)
    budget_utilization: float    # paid_total / annual_budget
    scale_factor: float          # 1.0 when no scaling was needed
    scaled: bool                 # True only for a material scaling (factor < 1 - 1e-12)
    rule: str
    basis: str = BASIS

    def as_dict(self) -> dict:
        return asdict(self)


def floor_to_cent(x):
    """Round DOWN to 2 decimals (array or scalar). Tiny epsilon guards float noise like 0.29*100."""
    return np.floor(np.asarray(x, dtype=float) * 100.0 + 1e-9) / 100.0


def weighted_cost(transfers, household_weight) -> float:
    """Weighted national cost: sum over months and households of transfer * weight (MAD/year)."""
    t = np.asarray(transfers, dtype=float)
    w = np.asarray(household_weight, dtype=float)
    per_household = t.sum(axis=0)
    return math.fsum((per_household * w).tolist())


def _validate(intended: np.ndarray, weights: np.ndarray, annual_budget: float) -> None:
    if intended.ndim != 2 or intended.size == 0:
        raise BudgetError("intended transfers must be a non-empty 2-D array (months x households)")
    if weights.ndim != 1 or weights.shape[0] != intended.shape[1]:
        raise BudgetError("household_weight must be 1-D with one value per household column")
    if not np.isfinite(intended).all() or (intended < 0).any():
        raise BudgetError("intended transfers must be finite and >= 0")
    if not np.isfinite(weights).all() or (weights <= 0).any():
        raise BudgetError("household_weight must be finite and > 0")
    if not math.isfinite(annual_budget) or annual_budget <= 0:
        raise BudgetError("annual_budget must be finite and > 0 (S0 does not use a budget)")


def enforce_budget(intended, household_weight, annual_budget: float,
                   rule: str = "proportional") -> tuple[np.ndarray, BudgetAccount]:
    """Return (paid, account). paid has the same shape as intended and its weighted cost is <= budget.

    intended: array (n_months, n_households), MAD per month, >= 0.
    Raises BudgetOverrunError if the final check fails (defensive; should be unreachable).
    """
    if rule not in IMPLEMENTED_RULES:
        raise NotImplementedError(
            f"overrun rule {rule!r} is not implemented (decision D9 pending); "
            f"available: {IMPLEMENTED_RULES}"
        )
    t = np.asarray(intended, dtype=float)
    w = np.asarray(household_weight, dtype=float)
    budget = float(annual_budget)
    _validate(t, w, budget)

    intended_total = weighted_cost(t, w)
    scale = 1.0 if intended_total <= budget else budget / intended_total
    # `scaled` flags a material scaling only: when intended == budget up to float rounding
    # error (e.g. a budget split), a factor like 0.9999999999999999 is applied but not reported.
    scaled = scale < 1.0 - 1e-12

    paid = floor_to_cent(t * scale)
    paid_total = weighted_cost(paid, w)
    if paid_total > budget * (1.0 + _REL_TOL):
        raise BudgetOverrunError(
            f"paid total {paid_total!r} exceeds annual budget {budget!r}"
        )

    account = BudgetAccount(
        annual_budget=budget,
        intended_total=intended_total,
        paid_total=paid_total,
        paid_total_sample=math.fsum(paid.sum(axis=0).tolist()),
        unmet_allocation=intended_total - paid_total,
        budget_utilization=paid_total / budget,
        scale_factor=scale,
        scaled=scaled,
        rule=rule,
    )
    return paid, account
