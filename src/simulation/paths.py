"""Where the ENCDM-derived populations are found.

Two places, in this order (paths relative to the repo root, the working directory of every tool):
  1. data/processed/...                          local working copy (git-ignored)
  2. analyse_population/data/processed/...       the versioned, byte-exact copy shipped with the repository
so a fresh clone runs the same commands as the author's machine. Evaluated when the modules are imported.
"""
from __future__ import annotations

from pathlib import Path

POPULATION_FILES = ("data/processed/population.csv", "analyse_population/data/processed/population.csv")
SENSITIVITY_DIRS = ("data/processed/sensitivity", "analyse_population/data/processed/sensitivity")


def real_population() -> str | None:
    """First existing real population file, or None."""
    return next((p for p in POPULATION_FILES if Path(p).exists()), None)


def sensitivity_dir() -> str | None:
    """First existing folder of population variants, or None."""
    return next((d for d in SENSITIVITY_DIRS if Path(d).is_dir()), None)
