"""Experiment runner (Step 11): replications x scenarios -> simulation_results.csv + run_metadata.json.

One function, `run_experiment`, is the single entry point (the CLI tools/run_experiment.py, and later
the MCP tool and the LLM agent, all call it).

Design (Person 2 choices, see docs/model_assumptions.md):
  * One replication = one seed (from shocks.replication_seeds). The shock array is generated ONCE per
    replication and shared by S0..S3 (matched shocks). Shocks are rounded to the cent BEFORE the model
    runs, so the exported amounts and the model's amounts are the same numbers.
  * Each (replication, scenario) is one Mesa CashTransferModel run.
  * Output follows Person 1's convention (D15-D17): one row per household x month x scenario x
    replication, 12 columns in the contract order, amounts in MAD per month rounded to cents.
  * Each replication is checked with Person 1's validator (tools/p1/validate_simulation_results.py)
    before it is written. A failure stops the run: nothing is corrected silently.
  * Modes:
      "dev"    : placeholders allowed, parameters passed explicitly. Files get the suffix `_dev`
                 (like `_mock` for fixtures) and run_metadata says reportable=false.
      "report" : every config must be approved, parameters come from the configs only (no overrides).
                 Files have no suffix.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import platform
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import mesa
import numpy as np
import pandas as pd

from src.simulation.clock import N_MONTHS
from src.simulation.consumption import ConsumptionConfig
from src.simulation.consumption import assert_reportable as assert_consumption_reportable
from src.simulation.model import CashTransferModel
from src.simulation.scenarios import SCENARIO_IDS, ScenarioConfig
from src.simulation.scenarios import assert_reportable as assert_scenario_reportable
from src.simulation.shocks import ShockConfig
from src.simulation.shocks import assert_reportable as assert_shock_reportable
from src.simulation.shocks import generate_shocks, replication_seeds

SCHEMA_VERSION = 1
MODES = ("dev", "report")
RESULT_COLUMNS = [
    "run_id", "scenario_id", "seed", "month", "household_id", "household_weight",
    "economic_shock", "transfer_amount", "disposable_resources", "consumption_outcome",
    "equiv_consumption_outcome", "eligible_baseline",
]
_VALIDATOR_PATH = Path(__file__).resolve().parents[2] / "tools" / "p1" / "validate_simulation_results.py"


class RunnerError(ValueError):
    """Invalid experiment request."""


@dataclass
class ExperimentResult:
    metadata: dict
    results: pd.DataFrame | None      # None when streamed to disk and keep_results=False
    results_path: Path | None
    metadata_path: Path | None


def _load_validator(path: Path = _VALIDATOR_PATH):
    spec = importlib.util.spec_from_file_location("p1_validate_simulation_results", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate_simulation_results


def _cents(x: np.ndarray) -> np.ndarray:
    """Round to 2 decimals; `+ 0.0` turns -0.0 into 0.0 so the CSV never contains '-0.0'."""
    return np.round(x, 2) + 0.0


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _scenario_frame(pop: pd.DataFrame, run_id: str, seed: int, model: CashTransferModel) -> pd.DataFrame:
    """Long table (month x household) for one finished model, in the contract column order."""
    n_months, n = model.shocks.shape
    out = model.outcomes()
    hid = pop["household_id"].to_numpy()
    frame = pd.DataFrame({
        "run_id": run_id,
        "scenario_id": model.scenario_id,
        "seed": int(seed),
        "month": np.repeat(np.arange(1, n_months + 1), n),
        "household_id": np.tile(hid, n_months),
        "household_weight": np.tile(pop["household_weight"].to_numpy(dtype=float), n_months),
        "economic_shock": model.shocks.reshape(-1),
        "transfer_amount": model.transfers.reshape(-1),
        "disposable_resources": _cents(out.disposable_resources.reshape(-1)),
        "consumption_outcome": _cents(out.consumption_outcome.reshape(-1)),
        "equiv_consumption_outcome": _cents(out.equiv_consumption_outcome.reshape(-1)),
        "eligible_baseline": np.tile(pop["eligible_baseline"].to_numpy(dtype=int), n_months),
    })
    return frame[RESULT_COLUMNS]


def run_experiment(
    population: pd.DataFrame,
    scenario_config: ScenarioConfig,
    shock_config: ShockConfig,
    consumption_config: ConsumptionConfig,
    *,
    n_replications: int,
    base_seed: int,
    mode: str = "dev",
    annual_budget: float | None = None,
    share: float | None = None,
    target: str = "eligible",
    scenarios: tuple[str, ...] = SCENARIO_IDS,
    out_dir: str | Path | None = None,
    keep_results: bool | None = None,
    population_path: str | Path | None = None,
    extra_metadata: dict | None = None,
    population_variant: str | None = None,
    run_tag: str | None = None,
) -> ExperimentResult:
    """Run all scenarios for every replication and (optionally) write the two output files.

    n_replications and base_seed have no default on purpose: the number of replications is pending (D13).
    annual_budget / share: explicit values for dev runs; forbidden in report mode (taken from the configs).
    out_dir: if given, results are streamed to <out_dir>/simulation_results[_dev].csv and the metadata is
    written to <out_dir>/run_metadata[_dev].json. If keep_results is None, results are kept in memory only
    when nothing is written to disk.
    """
    if mode not in MODES:
        raise RunnerError(f"mode must be one of {MODES}, got {mode!r}")
    if isinstance(n_replications, bool) or not isinstance(n_replications, int) or n_replications < 1:
        raise RunnerError(f"n_replications must be an integer >= 1, got {n_replications!r}")
    scenarios = tuple(scenarios)
    if not scenarios or any(s not in SCENARIO_IDS for s in scenarios) or len(set(scenarios)) != len(scenarios):
        raise RunnerError(f"scenarios must be distinct values among {SCENARIO_IDS}, got {scenarios!r}")

    if mode == "report":
        if annual_budget is not None or share is not None:
            raise RunnerError("report mode takes budget and share from the configs only; remove the overrides")
        assert_scenario_reportable(scenario_config)
        assert_shock_reportable(shock_config)
        assert_consumption_reportable(consumption_config)
        budget = scenario_config.annual_budget_mad
        chosen_share = consumption_config.transfer_consumption_share
    else:
        budget = annual_budget if annual_budget is not None else scenario_config.annual_budget_mad
        chosen_share = share if share is not None else consumption_config.transfer_consumption_share
    # (None budget / share is rejected by allocate / resolve_share with a clear message, no silent default)

    if keep_results is None:
        keep_results = out_dir is None
    suffix = "" if mode == "report" else "_dev"
    if population_variant:
        suffix = f"_{population_variant}{suffix}"
    if run_tag:                                  # documented sensitivity: simulation_results_<tag>.csv
        suffix = f"_{run_tag}{suffix}"
    results_path = metadata_path = None
    if out_dir is not None:
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        results_path = out_dir / f"simulation_results{suffix}.csv"
        metadata_path = out_dir / f"run_metadata{suffix}.json"
        if results_path.exists():
            results_path.unlink()   # never append to an old file

    pop = population.reset_index(drop=True)
    validate = _load_validator()
    seeds = replication_seeds(base_seed, n_replications)
    baseline = pop["baseline_consumption"].to_numpy(dtype=float)

    frames: list[pd.DataFrame] = []
    runs: dict = {}
    n_rows = 0
    first_write = True
    for run_id, seed in seeds.items():
        # matched shocks: generated once, rounded to the cent, shared by every scenario of this replication
        shocks = _cents(generate_shocks(baseline, seed=seed, config=shock_config, n_months=N_MONTHS))
        rep_frames, rep_info = [], {}
        for scenario_id in scenarios:
            model = CashTransferModel(
                pop, scenario_id, shocks, scenario_config, consumption_config,
                annual_budget=None if scenario_id == "S0" else budget,
                share=chosen_share, target=target, n_months=N_MONTHS, rng=seed,
            ).run()
            rep_frames.append(_scenario_frame(pop, run_id, seed, model))
            rep_info[scenario_id] = {
                "budget_account": None if model.account is None else model.account.as_dict(),
                "diagnostics": model.allocation_diagnostics,
            }
        rep = pd.concat(rep_frames, ignore_index=True)
        try:
            validate(rep, pop)
        except ValueError as err:
            raise RunnerError(f"{run_id}: output rejected by Person 1's validator, nothing written for it.\n{err}") from err
        n_rows += len(rep)
        runs[run_id] = {"seed": seed, "n_rows": int(len(rep)), "scenarios": rep_info}
        if results_path is not None:
            rep.to_csv(results_path, mode="w" if first_write else "a", header=first_write, index=False)
            first_write = False
        if keep_results:
            frames.append(rep)

    results = pd.concat(frames, ignore_index=True) if keep_results else None

    metadata = {
        "schema_version": SCHEMA_VERSION,
        "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": mode,
        "reportable": mode == "report",
        "warning": None if mode == "report" else
        "DEV RUN WITH PLACEHOLDER PARAMETERS: these numbers are not results and must not be reported or cited.",
        "scenarios": list(scenarios),
        "target": target,
        "n_months": N_MONTHS,
        "n_replications": n_replications,
        "base_seed": int(base_seed),
        "replication_seeds": seeds,
        "annual_budget_mad": None if budget is None else float(budget),
        "budget_basis": "weighted_national_MAD_per_year",
        "transfer_consumption_share": None if chosen_share is None else float(chosen_share),
        "configs": {
            "scenarios": scenario_config.as_dict(),
            "shocks": shock_config.as_dict(),
            "consumption": consumption_config.as_dict(),
        },
        "shock_rounding": "shocks rounded to the cent before the model runs; same array in every scenario of a replication",
        "population": {
            "path": None if population_path is None else str(population_path),
            "sha256": None if population_path is None or not Path(population_path).exists()
            else _sha256(Path(population_path)),
            "n_households": int(len(pop)),
            "sum_household_weight": float(pop["household_weight"].sum()),
            "variant": population_variant or "base",
        },
        "validation": {
            "validator": "tools/p1/validate_simulation_results.py",
            "passed_for_every_replication": True,   # a failure raises before reaching this point
        },
        "output": {
            "simulation_results": None if results_path is None else str(results_path),
            "n_rows": int(n_rows),
            "columns": RESULT_COLUMNS,
        },
        "runs": runs,
        "environment": {
            "python": platform.python_version(),
            "mesa": mesa.__version__,
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
    }
    if extra_metadata:
        metadata["extra"] = extra_metadata
    if metadata_path is not None:
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, ensure_ascii=False)
    return ExperimentResult(metadata, results, results_path, metadata_path)

