"""Tests for src/simulation/population_loader.py (tasks A1, A2). Mock data only."""
from pathlib import Path

import pandas as pd
import pytest

from src.simulation.population_loader import (
    REQUIRED_COLUMNS,
    HouseholdAgent,
    PopulationValidationError,
    build_agents,
    load_population,
    validate_population,
)

MOCK = Path("data/mock/population_mock.csv")
from src.simulation import paths as _paths  # noqa: E402
REAL = Path(_paths.real_population() or "data/processed/population.csv")   # local copy, else the versioned one  # optional, git-ignored, from Person 1


@pytest.fixture
def mock_df():
    return pd.read_csv(MOCK, dtype={"household_id": str})


def test_loads_mock_with_contract_columns():
    df = load_population(MOCK)
    assert list(df.columns) == REQUIRED_COLUMNS
    assert len(df) == 20
    assert df["household_id"].map(type).eq(str).all()


def test_mock_has_no_problems(mock_df):
    assert validate_population(mock_df) == []


def test_agents_match_rows():
    df = load_population(MOCK)
    agents = build_agents(df)
    assert len(agents) == len(df)
    assert all(isinstance(a, HouseholdAgent) for a in agents)
    first = df.iloc[0]
    assert agents[0].household_id == first["household_id"]
    assert agents[0].household_size == first["household_size"]
    assert agents[0].baseline_consumption == pytest.approx(first["baseline_consumption"])
    assert agents[0].eligible_baseline in (0, 1)


def test_missing_column_reported(mock_df):
    problems = validate_population(mock_df.drop(columns=["region"]))
    assert any("missing columns" in p for p in problems)


def test_extra_column_reported(mock_df):
    mock_df["poverty_line"] = 1.0
    assert any("unexpected columns" in p for p in validate_population(mock_df))


def test_duplicate_household_id(mock_df):
    mock_df.loc[1, "household_id"] = mock_df.loc[0, "household_id"]
    assert any("duplicate" in p for p in validate_population(mock_df))


@pytest.mark.parametrize("col", [
    "household_weight", "baseline_consumption", "equivalence_factor", "equiv_consumption",
])
def test_non_positive_values(mock_df, col):
    mock_df.loc[0, col] = 0
    assert any(col in p and "<= 0" in p for p in validate_population(mock_df))


def test_children_exceed_household_size(mock_df):
    mock_df.loc[0, "children_count"] = mock_df.loc[0, "household_size"] + 1
    assert any("children_count" in p for p in validate_population(mock_df))


def test_bad_eligibility_value(mock_df):
    mock_df.loc[0, "eligible_baseline"] = 2
    assert any("eligible_baseline" in p for p in validate_population(mock_df))


def test_bad_urban_rural(mock_df):
    mock_df.loc[0, "urban_rural"] = "urban"
    assert any("urban_rural" in p for p in validate_population(mock_df))


def test_missing_value_reported(mock_df):
    mock_df.loc[0, "region"] = None
    assert any("missing value" in p for p in validate_population(mock_df))


def test_validate_does_not_modify_input(mock_df):
    before = mock_df.copy(deep=True)
    validate_population(mock_df)
    pd.testing.assert_frame_equal(mock_df, before)


def test_load_raises_on_invalid_file(tmp_path, mock_df):
    mock_df.loc[0, "household_weight"] = -1
    bad = tmp_path / "bad.csv"
    mock_df.to_csv(bad, index=False)
    with pytest.raises(PopulationValidationError):
        load_population(bad)


@pytest.mark.skipif(not REAL.exists(), reason="real population.csv not present locally")
def test_real_population_control_totals():
    """Control totals reported by Person 1 (D-register, commit 34b1e5b)."""
    df = load_population(REAL)
    assert len(df) == 15970
    assert df["household_weight"].sum() == pytest.approx(7190456, rel=1e-9)
    assert int(df["eligible_baseline"].sum()) == 1998
