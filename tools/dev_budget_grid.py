"""DEV tool: S1-S3 on the real population at the dev budget grid (placeholders, never reportable).

Usage (from the repo root, venv active):
    python tools/dev_budget_grid.py
Needs data/processed/population.csv (Person 1's real file, git-ignored).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.simulation.population_loader import load_population  # noqa: E402
from src.simulation.scenarios import (  # noqa: E402
    allocate,
    annual_budget_from_fraction,
    load_scenario_config,
)

real = load_population("data/processed/population.csv")
cfg = load_scenario_config("configs/scenarios.yaml")

for fraction in cfg.budget_dev_fractions:
    budget = annual_budget_from_fraction(real, fraction)
    parts = []
    for scenario in ("S1", "S2", "S3"):
        r = allocate(real, scenario, cfg, annual_budget=budget)
        parts.append(
            f"{scenario}: rec={r.diagnostics['n_recipients']} "
            f"util={r.account.budget_utilization:.4f} scaled={r.account.scaled}"
        )
    print(f"{fraction * 100:.1f}% = {budget / 1e9:.3f} bn | " + " | ".join(parts))
