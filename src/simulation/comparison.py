"""Side-by-side model for the Mesa viewer (Step 12): S0..S3 stepped together, month by month.

ComparisonModel owns four CashTransferModel instances (one per scenario) fed with the SAME shocks
(matched shocks) and the same placeholder parameters, and exposes monthly reporters per scenario so
that SolaraViz can plot all scenarios on one chart.

DEV TOOL: budget fraction and consumption share come from sliders and are dev placeholders (D9, D11).
The monitoring indicators here (household-weighted mean equivalised consumption, share of households
below the poverty line) are for watching the model run; Person 1's analysis owns the official
indicators (scenario_metrics.csv). Nothing shown by the viewer is a result.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import mesa
import numpy as np

from src.simulation.clock import N_MONTHS
from src.simulation.consumption import load_consumption_config
from src.simulation.model import CashTransferModel
from src.simulation.population_loader import load_population
from src.simulation.scenarios import (SCENARIO_IDS, annual_budget_from_fraction, load_scenario_config,
                                      poverty_line_monthly)
from src.simulation.shocks import generate_shocks, load_shock_config

REAL_PATH = "data/processed/population.csv"
MOCK_PATH = "data/mock/population_mock.csv"


@lru_cache(maxsize=4)
def _population(path: str):
    return load_population(path)


@lru_cache(maxsize=1)
def _configs():
    return (load_scenario_config("configs/scenarios.yaml"), load_shock_config("configs/shocks.yaml"),
            load_consumption_config("configs/consumption.yaml"))


def default_population_path() -> str:
    """Real file if present locally, otherwise the committed mock."""
    return REAL_PATH if Path(REAL_PATH).exists() else MOCK_PATH


class ComparisonModel(mesa.Model):
    def __init__(self, budget_fraction: float = 0.005, share: float = 0.75, seed: int = 21,
                 target: str = "eligible", population_path: str | None = None, rng=None):
        super().__init__(rng=rng if rng is not None else seed)
        self.population_path = population_path or default_population_path()
        pop = _population(self.population_path)
        scn, shk, con = _configs()
        self.budget_fraction = float(budget_fraction)
        self.share = float(share)
        self.seed_value = int(seed)
        self.target = target
        self.annual_budget = annual_budget_from_fraction(pop, self.budget_fraction)
        self.using_mock = self.population_path == MOCK_PATH
        self.current_month = 0

        shocks = generate_shocks(pop["baseline_consumption"], seed=self.seed_value, config=shk)
        shocks = np.round(shocks, 2) + 0.0
        self.scenario_models = {
            sid: CashTransferModel(pop, sid, shocks, scn, con,
                                   annual_budget=None if sid == "S0" else self.annual_budget,
                                   share=self.share, target=target, rng=self.seed_value)
            for sid in SCENARIO_IDS
        }
        self._weights = pop["household_weight"].to_numpy(dtype=float)
        self._line = poverty_line_monthly(pop, scn)       # MAD per person per month, by household
        self._size = pop["household_size"].to_numpy(dtype=float)

        reporters = {}
        for sid in SCENARIO_IDS:
            reporters[f"{sid}_mean_equiv_consumption"] = self._reporter(sid, "mean")
            reporters[f"{sid}_share_below_line"] = self._reporter(sid, "below")
            reporters[f"{sid}_poverty_gap"] = self._reporter(sid, "gap")
            reporters[f"{sid}_transfers_paid"] = self._reporter(sid, "paid")
        self.datacollector = mesa.DataCollector(model_reporters=reporters)

    def _reporter(self, sid: str, kind: str):
        def read(_model=None):
            m = self.scenario_models[sid]
            t = m.current_month - 1
            if t < 0:
                return float("nan")
            if kind == "mean":
                return float(np.sum(m.equiv_consumption[t] * self._weights) / np.sum(self._weights))
            if kind == "below":   # household-weighted share, equivalised consumption strictly below the line
                below = m.equiv_consumption[t] < self._line
                return float(np.sum(self._weights * below) / np.sum(self._weights))
            if kind == "gap":     # household-weighted mean shortfall as a share of the line (0 if not poor)
                gap = np.clip(self._line - m.equiv_consumption[t], 0.0, None) / self._line
                return float(np.sum(self._weights * gap) / np.sum(self._weights))
            return float(np.sum(m.transfers[t] * self._weights))      # weighted MAD paid this month
        return read

    def step(self) -> None:
        if self.current_month >= N_MONTHS:
            self.running = False
            return
        self.current_month += 1
        for m in self.scenario_models.values():
            m.step()
        self.datacollector.collect(self)
        if self.current_month >= N_MONTHS:
            self.running = False

    def budget_table(self) -> list[dict]:
        """One row per scenario: recipients and budget use (for the viewer's table)."""
        rows = []
        for sid, m in self.scenario_models.items():
            acc = m.account
            rows.append({
                "scenario": sid,
                "recipients (sample households)": m.allocation_diagnostics["n_recipients"],
                "paid / budget": "-" if acc is None else f"{acc.budget_utilization:.4f}",
                "scaled down": "-" if acc is None else ("yes" if acc.scaled else "no"),
            })
        return rows
