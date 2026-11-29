"""Load and validate population.csv, and build household agents.

Component: Behavior Simulator (Person 2), tasks A1 and A2.
Contract: Master Project Document section 9 (population.csv), as documented by
Person 1 in contracts/data_dictionary.md. Schemas are frozen: do not change them here.

Units (Person 1, D2/D4): baseline_consumption in MAD per month (2014 prices);
equiv_consumption in MAD per person per month; equivalence_factor = household size.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = [
    "household_id", "household_weight", "region", "urban_rural", "household_size",
    "children_count", "baseline_consumption", "equivalence_factor",
    "equiv_consumption", "eligible_baseline",
]
URBAN_RURAL_VALUES = {"urbain", "rural"}  # Person 1 dictionary; not in the Master Doc
POSITIVE_COLUMNS = [
    "household_weight", "baseline_consumption", "equivalence_factor", "equiv_consumption",
]


class PopulationValidationError(ValueError):
    """Raised when population.csv does not match the shared contract."""


@dataclass(frozen=True)
class HouseholdAgent:
    """One household. Attributes only; behaviour is added in later steps.

    State variables (shocks, transfers, consumption) are deliberately NOT stored
    here yet: they depend on pending decisions D9-D11.
    """
    household_id: str
    household_weight: float
    region: str
    urban_rural: str
    household_size: int
    children_count: int
    baseline_consumption: float
    equivalence_factor: float
    equiv_consumption: float
    eligible_baseline: int


def validate_population(df: pd.DataFrame) -> list[str]:
    """Return a list of problems (empty list = valid). Never modifies df."""
    problems: list[str] = []

    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        return [f"missing columns: {missing}"]
    extra = [c for c in df.columns if c not in REQUIRED_COLUMNS]
    if extra:
        problems.append(f"unexpected columns: {extra}")
    if len(df) == 0:
        return problems + ["file has no rows"]

    cols = df[REQUIRED_COLUMNS]
    null_counts = cols.isna().sum()
    for col, n in null_counts[null_counts > 0].items():
        problems.append(f"{col}: {n} missing value(s) (no column is nullable)")
    if problems and any("missing value" in p for p in problems):
        return problems  # numeric checks below need complete data

    if df["household_id"].duplicated().any():
        n = int(df["household_id"].duplicated().sum())
        problems.append(f"household_id: {n} duplicate(s)")

    for col in POSITIVE_COLUMNS + ["household_size", "children_count", "eligible_baseline"]:
        if not pd.api.types.is_numeric_dtype(df[col]):
            problems.append(f"{col}: not numeric (dtype {df[col].dtype})")
    if problems and any("not numeric" in p for p in problems):
        return problems

    for col in POSITIVE_COLUMNS:
        n = int((df[col] <= 0).sum())
        if n:
            problems.append(f"{col}: {n} value(s) <= 0")
    if (df["household_size"] < 1).any():
        problems.append("household_size: value(s) < 1")
    if ((df["household_size"] % 1) != 0).any():
        problems.append("household_size: non-integer value(s)")
    if ((df["children_count"] % 1) != 0).any():
        problems.append("children_count: non-integer value(s)")
    if ((df["children_count"] < 0) | (df["children_count"] > df["household_size"])).any():
        problems.append("children_count: outside 0..household_size")
    if not df["eligible_baseline"].isin([0, 1]).all():
        problems.append("eligible_baseline: values outside {0, 1}")
    bad = set(df["urban_rural"].unique()) - URBAN_RURAL_VALUES
    if bad:
        problems.append(f"urban_rural: unexpected value(s) {sorted(bad)}")
    return problems


def load_population(path: str | Path) -> pd.DataFrame:
    """Read population.csv (household_id kept as text) and validate it."""
    df = pd.read_csv(path, dtype={"household_id": str})
    problems = validate_population(df)
    if problems:
        raise PopulationValidationError(
            f"{path} is invalid:\n- " + "\n- ".join(problems)
        )
    out = df[REQUIRED_COLUMNS].copy()
    out["household_size"] = out["household_size"].astype(int)
    out["children_count"] = out["children_count"].astype(int)
    out["eligible_baseline"] = out["eligible_baseline"].astype(int)
    return out.reset_index(drop=True)


def build_agents(df: pd.DataFrame) -> list[HouseholdAgent]:
    """Create one HouseholdAgent per row, in file order."""
    return [HouseholdAgent(**row) for row in df.to_dict(orient="records")]
