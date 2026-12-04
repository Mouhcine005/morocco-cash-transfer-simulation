"""DEV tool: run the Mesa model for S0-S3 on the real population with placeholder parameters.

Usage (from the repo root, venv active):
    python tools/dev_mesa_run.py
All parameters are dev placeholders (budget 0.5% of consumption, consumption share 0.75, shocks from
configs/shocks.yaml, seed 21). The numbers are NOT results and must never be reported.
Needs data/processed/population.csv (Person 1's real file, git-ignored).
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.simulation.consumption import load_consumption_config  # noqa: E402
from src.simulation.model import CashTransferModel  # noqa: E402
from src.simulation.population_loader import load_population  # noqa: E402
from src.simulation.scenarios import annual_budget_from_fraction, load_scenario_config  # noqa: E402
from src.simulation.shocks import generate_shocks, load_shock_config  # noqa: E402

real = load_population("data/processed/population.csv")
scn = load_scenario_config("configs/scenarios.yaml")
con = load_consumption_config("configs/consumption.yaml")
shock_cfg = load_shock_config("configs/shocks.yaml")

budget = annual_budget_from_fraction(real, 0.005)
shocks = generate_shocks(real["baseline_consumption"], seed=21, config=shock_cfg)   # same shocks for all scenarios
print(f"DEV RUN (placeholders, not results): budget = {budget / 1e9:.3f} bn MAD/yr, share = 0.75, seed = 21")

for scenario in ("S0", "S1", "S2", "S3"):
    start = time.time()
    model = CashTransferModel(real, scenario, shocks, scn, con,
                              annual_budget=budget if scenario != "S0" else None, share=0.75, rng=1).run()
    seconds = time.time() - start
    summary = model.monthly_summary()
    util = "-" if model.account is None else f"{model.account.budget_utilization:.4f}"
    print(f"{scenario}: agents={len(model.agents)} recipients={model.allocation_diagnostics['n_recipients']} "
          f"util={util} mean_equiv_consumption={summary['weighted_mean_equiv_consumption'].mean():.2f} "
          f"({seconds:.1f}s)")
