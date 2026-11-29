"""Model clock (task A3).

Months are numbered 1..12, as in Person 1's simulation_results.csv convention.
Amounts are MAD per month. Payment timing and shock timing *within* a month are
still pending (docs/model_assumptions.md, A3): this module only fixes the indexing.
"""
from __future__ import annotations

N_MONTHS = 12
MONTHS = tuple(range(1, N_MONTHS + 1))


def month_to_index(month: int) -> int:
    """Map month number (1..12) to a zero-based array index (0..11)."""
    if isinstance(month, bool) or not isinstance(month, int) or not 1 <= month <= N_MONTHS:
        raise ValueError(f"month must be an integer in 1..{N_MONTHS}, got {month!r}")
    return month - 1


def index_to_month(index: int) -> int:
    """Map a zero-based array index (0..11) to the month number (1..12)."""
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < N_MONTHS:
        raise ValueError(f"index must be an integer in 0..{N_MONTHS - 1}, got {index!r}")
    return index + 1
