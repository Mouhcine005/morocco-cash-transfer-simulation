"""Mesa household agent (task A2). One agent per household of population.csv.

Each agent holds the agreed population attributes (Master Document section 9, as documented by
Person 1) and, at each monthly step, applies the shock and the transfer it is given and its
consumption response. The agent does NOT decide the shock or the transfer: shocks come from the
matched shock array (same in S0-S3) and transfers from the scenario allocation, both prepared by
the model. The consumption rule is src/simulation/consumption.py (decision D11 pending: placeholder).

Note: population_loader.HouseholdAgent is a plain, frozen data record with the same attributes
(Step 5). This class is the behavioural Mesa agent.
"""
from __future__ import annotations

import mesa

from src.simulation.consumption import consumption_scalar


class HouseholdAgent(mesa.Agent):
    def __init__(self, model, row: int, household_id: str, household_weight: float, region: str,
                 urban_rural: str, household_size: int, children_count: int,
                 baseline_consumption: float, equivalence_factor: float,
                 equiv_consumption: float, eligible_baseline: int):
        super().__init__(model)
        self.row = row                          # position in the population (column of the arrays)
        self.household_id = household_id
        self.household_weight = household_weight
        self.region = region
        self.urban_rural = urban_rural
        self.household_size = household_size
        self.children_count = children_count
        self.baseline_consumption = baseline_consumption
        self.equivalence_factor = equivalence_factor
        self.equiv_consumption = equiv_consumption
        self.eligible_baseline = eligible_baseline
        # state of the current month (MAD per month)
        self.economic_shock = 0.0
        self.transfer_amount = 0.0
        self.disposable_resources = baseline_consumption
        self.consumption_outcome = baseline_consumption
        self.equiv_consumption_outcome = equiv_consumption

    def step(self) -> None:
        """One month: receive shock and transfer, then consume."""
        t = self.model.current_month - 1
        self.economic_shock = float(self.model.shocks[t, self.row])
        self.transfer_amount = float(self.model.transfers[t, self.row])
        self.disposable_resources = self.baseline_consumption + self.economic_shock + self.transfer_amount
        self.consumption_outcome = consumption_scalar(
            self.baseline_consumption, self.economic_shock, self.transfer_amount, self.model.share
        )
        self.equiv_consumption_outcome = self.consumption_outcome / self.equivalence_factor
        # record into the model's result arrays
        self.model.disposable[t, self.row] = self.disposable_resources
        self.model.consumption[t, self.row] = self.consumption_outcome
        self.model.equiv_consumption[t, self.row] = self.equiv_consumption_outcome
