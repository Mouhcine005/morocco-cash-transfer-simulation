"""Mesa viewer (Step 12). Run from the repo root, venv active:

    solara run src/visualization/app.py

Needs the extras in requirements-viz.txt. Shows S0-S3 side by side, month by month, with the SAME
shocks. Sliders (budget fraction, consumption share, seed, target) are DEV PLACEHOLDERS (D9, D11):
nothing on screen is a result. Uses data/processed/population.csv if present, else the mock.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import solara  # noqa: E402
from mesa.visualization import Slider, SolaraViz, make_plot_component  # noqa: E402
from mesa.visualization.utils import update_counter  # noqa: E402

from src.simulation.comparison import ComparisonModel, default_population_path  # noqa: E402

COLORS = {"S0": "tab:gray", "S1": "tab:blue", "S2": "tab:orange", "S3": "tab:green"}


def _series(suffix: str) -> dict:
    return {f"{sid}_{suffix}": color for sid, color in COLORS.items()}


@solara.component
def DevBanner(model):
    update_counter.get()          # re-render when the model steps or is reset
    source = "MOCK population (20 invented households)" if model.using_mock else "real population.csv"
    solara.Warning(
        f"DEV VIEWER, placeholder parameters, not results. Population: {source}. "
        f"Month {model.current_month}/12. Budget {model.annual_budget / 1e9:.3f} bn MAD/yr "
        f"({model.budget_fraction:.2%} of weighted consumption), share {model.share}, seed {model.seed_value}."
    )


@solara.component
def BudgetTable(model):
    update_counter.get()
    import pandas as pd
    solara.DataFrame(pd.DataFrame(model.budget_table()))


model_params = {
    "budget_fraction": Slider("Budget fraction (DEV)", 0.005, 0.001, 0.02, 0.001),
    "share": Slider("Consumption share (DEV)", 0.75, 0.0, 1.0, 0.05),
    "seed": Slider("Seed", 21, 1, 200, 1),
    "target": {"type": "Select", "value": "eligible", "values": ["eligible", "pauvre_only"],
               "label": "Targeting"},
    "population_path": default_population_path(),
}

model = ComparisonModel(population_path=default_population_path())

page = SolaraViz(
    model,
    components=[
        (DevBanner, 0),
        make_plot_component(_series("mean_equiv_consumption")),
        make_plot_component(_series("share_below_line")),
        make_plot_component(_series("poverty_gap")),
        make_plot_component(_series("transfers_paid")),
        (BudgetTable, 0),
    ],
    model_params=model_params,
    name="Morocco cash-transfer simulation (dev viewer)",
)
