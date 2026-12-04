"""Mesa model of one scenario in one replication (tasks A3-A5, A12).

Structure:
  * institution level (not a household): the scenario's allocation and the common budget are
    computed once, at construction, with scenarios.allocate (-> budget.enforce_budget). The transfer
    plan depends only on baseline attributes (equal monthly installments), so it can be fixed upfront.
  * household level: one HouseholdAgent per row of the population; model.step() = one month.
  * shocks are INPUT (matched shocks, generated once per replication and shared by S0-S3).
Everything policy-related is a labelled placeholder (D9-D11 pending): the model refuses to run
without an explicit budget and consumption share while the configs are placeholders.
"""
from __future__ import annotations

import mesa
import numpy as np
import pandas as pd

from src.simulation.clock import N_MONTHS
from src.simulation.consumption import ConsumptionConfig, Outcomes, resolve_share
from src.simulation.household_agent import HouseholdAgent
from src.simulation.scenarios import ScenarioConfig, allocate


class CashTransferModel(mesa.Model):
    def __init__(self, population: pd.DataFrame, scenario_id: str, shocks: np.ndarray,
                 scenario_config: ScenarioConfig, consumption_config: ConsumptionConfig,
                 annual_budget: float | None = None, share: float | None = None,
                 target: str = "eligible", n_months: int = N_MONTHS, rng=None):
        super().__init__(rng=rng)
        n = len(population)
        shocks = np.asarray(shocks, dtype=float)
        if shocks.shape != (n_months, n) or not np.isfinite(shocks).all():
            raise ValueError(f"shocks must be finite with shape ({n_months}, {n}), got {shocks.shape}")
        self.scenario_id = scenario_id
        self.n_months = n_months
        self.population = population
        self.shocks = shocks
        self.share = resolve_share(consumption_config, share)

        allocation = allocate(population, scenario_id, scenario_config, annual_budget=annual_budget,
                              n_months=n_months, target=target)
        self.transfers = allocation.transfers            # (n_months, n), MAD per month, paid
        self.account = allocation.account                # BudgetAccount, None for S0
        self.allocation_diagnostics = allocation.diagnostics

        self.disposable = np.full((n_months, n), np.nan)
        self.consumption = np.full((n_months, n), np.nan)
        self.equiv_consumption = np.full((n_months, n), np.nan)
        self.household_weight = population["household_weight"].to_numpy(dtype=float)
        self.current_month = 0

        for row, rec in enumerate(population.to_dict(orient="records")):
            HouseholdAgent(self, row=row, **rec)

        self.datacollector = mesa.DataCollector(model_reporters={
            "weighted_transfers_paid": self._weighted_transfers_paid,
            "weighted_mean_equiv_consumption": self._weighted_mean_equiv_consumption,
            "n_recipients": self._n_recipients,
        })

    # --- model-level reporters (current month) ---
    def _weighted_transfers_paid(self) -> float:
        return float(np.sum(self.transfers[self.current_month - 1] * self.household_weight))

    def _weighted_mean_equiv_consumption(self) -> float:
        row = self.equiv_consumption[self.current_month - 1]
        return float(np.sum(row * self.household_weight) / np.sum(self.household_weight))

    def _n_recipients(self) -> int:
        return int((self.transfers[self.current_month - 1] > 0).sum())

    # --- dynamics ---
    def step(self) -> None:
        """Advance one month (1..n_months)."""
        if self.current_month >= self.n_months:
            raise RuntimeError(f"model already ran {self.n_months} months")
        self.current_month += 1
        self.agents.do("step")
        self.datacollector.collect(self)

    def run(self) -> "CashTransferModel":
        while self.current_month < self.n_months:
            self.step()
        return self

    def outcomes(self) -> Outcomes:
        """Results after the full run, in the same container as consumption.compute_outcomes."""
        if self.current_month < self.n_months:
            raise RuntimeError("run the model for all months first")
        return Outcomes(self.disposable, self.consumption, self.equiv_consumption, self.share)

    def monthly_summary(self) -> pd.DataFrame:
        """One row per month: weighted transfers paid, weighted mean equivalised consumption, recipients."""
        return self.datacollector.get_model_vars_dataframe()
