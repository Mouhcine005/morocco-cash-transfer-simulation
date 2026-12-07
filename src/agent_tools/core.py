"""Tool layer for the agents (Step 13): plain Python functions, no MCP and no LLM in here.

The MCP server (server.py) only wraps these functions, so they are tested directly.
Rules (same spirit as the course TPs):
  * every argument is validated BEFORE anything runs (TP5: check all conditions, then act);
  * run labels are generated here and re-checked on read (no path traveling, like os.path.basename in TP4);
  * every attempt, successful or failed, is appended to an append-only ledger (registry.jsonl): this is
    the agents' memory of what was run and what happened;
  * a tool never invents numbers: it returns what the model, the budget module or the validator computed;
  * reportable runs are refused while parameters are placeholders, and never allowed on the mock.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.simulation.consumption import load_consumption_config
from src.simulation.population_loader import load_population
from src.simulation import paths
from src.simulation.runner import _load_validator, run_experiment
from src.simulation.scenarios import (SCENARIO_IDS, TARGETS, annual_budget_from_fraction,
                                      load_scenario_config)
from src.simulation.shocks import load_shock_config

REAL_POPULATION = paths.real_population() or "data/processed/population.csv"   # local copy, else the versioned one
MOCK_POPULATION = "data/mock/population_mock.csv"
MAX_REPLICATIONS_PER_CALL = 10
POPULATION_VARIANTS = ("pauvre_seul", "dam_sans_g9", "enfants_18", "calage_taille")
SENSITIVITY_DIR = paths.sensitivity_dir() or "data/processed/sensitivity"
BUDGET_FRACTION_RANGE = (0.0005, 0.05)      # tool guard for dev runs, NOT a policy range
_LABEL = re.compile(r"^run_\d{4}$")


SIMULATEUR_PROMPT = (
    "Tu es le Simulateur-Comportements. Lance les scénarios avec run_scenario, vérifie chaque run avec "
    "validate_output, lis les comptes budgétaires avec get_budget_account. Ne calcule ni n'invente "
    "jamais de chiffre : ne cite que ce que les outils renvoient. Tant que les paramètres sont des "
    "placeholders, tout run est 'dev' et ne doit pas être présenté comme un résultat."
)


class ToolError(ValueError):
    """A refused or failed tool call. The message is returned to the model as text."""


@dataclass(frozen=True)
class ToolContext:
    root: Path = field(default_factory=lambda: Path(os.environ.get("CASH_SIM_RUNS_DIR", "outputs/runs")))
    population_path: str | None = None       # None: env CASH_SIM_POPULATION, else real file, else mock
    assumptions_path: Path = Path("docs/model_assumptions.md")
    config_dir: str = "configs"              # tests point this at placeholder copies of the configs

    @property
    def registry(self) -> Path:
        return self.root / "registry.jsonl"

    def resolve_population(self) -> str:
        if self.population_path:
            return self.population_path
        env = os.environ.get("CASH_SIM_POPULATION")
        if env:
            return env
        return REAL_POPULATION if Path(REAL_POPULATION).exists() else MOCK_POPULATION


# ---------------------------------------------------------------- ledger (memory)
def _read_ledger(ctx: ToolContext) -> list[dict]:
    if not ctx.registry.exists():
        return []
    with open(ctx.registry, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _append_ledger(ctx: ToolContext, entry: dict) -> None:
    ctx.root.mkdir(parents=True, exist_ok=True)
    with open(ctx.registry, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _next_label(ctx: ToolContext) -> str:
    return f"run_{len(_read_ledger(ctx)) + 1:04d}"


def _check_label(label: str) -> str:
    if not isinstance(label, str) or not _LABEL.match(label):
        raise ToolError(f"invalid run label {label!r}; labels look like 'run_0001' (see list_runs)")
    return label


def _entry(ctx: ToolContext, label: str) -> dict:
    _check_label(label)
    for e in _read_ledger(ctx):
        if e["label"] == label:
            return e
    raise ToolError(f"unknown run {label!r}; call list_runs to see existing runs")


# ---------------------------------------------------------------- tools
def run_scenario(ctx: ToolContext, budget_fraction: float, share: float, replications: int,
                 base_seed: int, target: str = "eligible", mode: str = "dev",
                 population_variant: str | None = None) -> dict:
    """Run S0-S3 for `replications` replications (matched shocks) and record the run in the ledger."""
    if mode not in ("dev", "report"):
        raise ToolError("mode must be 'dev' or 'report'")
    if isinstance(replications, bool) or not isinstance(replications, int) \
            or not 1 <= replications <= MAX_REPLICATIONS_PER_CALL:
        raise ToolError(f"replications must be an integer in 1..{MAX_REPLICATIONS_PER_CALL}")
    if isinstance(base_seed, bool) or not isinstance(base_seed, int) or base_seed < 0:
        raise ToolError("base_seed must be a non-negative integer")
    if target not in TARGETS:
        raise ToolError(f"target must be one of {TARGETS}")
    if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0.0 <= share <= 1.0:
        raise ToolError("share must be a number in [0, 1]")
    lo, hi = BUDGET_FRACTION_RANGE
    if isinstance(budget_fraction, bool) or not isinstance(budget_fraction, (int, float)) \
            or not lo <= budget_fraction <= hi:
        raise ToolError(f"budget_fraction must be in [{lo}, {hi}] (dev guard, not a policy range)")

    if population_variant is not None and population_variant not in POPULATION_VARIANTS:
        raise ToolError(f"population_variant must be one of {POPULATION_VARIANTS} or omitted (base population)")
    if population_variant is None:
        pop_path = ctx.resolve_population()
    else:
        pop_path = f"{SENSITIVITY_DIR}/population_{population_variant}.csv"
        if not Path(pop_path).exists():
            raise ToolError(f"population file for variant {population_variant!r} not found: {pop_path}")
    if mode == "report" and pop_path == MOCK_POPULATION:
        raise ToolError("report mode is refused on the mock population")
    label = _next_label(ctx)
    base = {"label": label, "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": mode, "population_path": pop_path, "population_variant": population_variant or "base",
            "params": {"budget_fraction": budget_fraction, "share": share, "replications": replications,
                       "base_seed": base_seed, "target": target}}
    try:
        pop = load_population(pop_path)
        scn = load_scenario_config(f"{ctx.config_dir}/scenarios.yaml")
        shk = load_shock_config(f"{ctx.config_dir}/shocks.yaml")
        con = load_consumption_config(f"{ctx.config_dir}/consumption.yaml")
        out_dir = ctx.root / label
        if mode == "report":
            # report mode takes everything from the approved configs; fractions/shares are not accepted
            res = run_experiment(pop, scn, shk, con, n_replications=replications, base_seed=base_seed,
                                 mode="report", target=target, out_dir=out_dir, population_path=pop_path,
                                 population_variant=population_variant)
        else:
            res = run_experiment(
                pop, scn, shk, con, n_replications=replications, base_seed=base_seed, mode="dev",
                annual_budget=annual_budget_from_fraction(pop, budget_fraction), share=share,
                target=target, out_dir=out_dir, population_path=pop_path, population_variant=population_variant,
                extra_metadata={"budget_fraction_of_weighted_annual_consumption": budget_fraction,
                                "run_label": label})
    except Exception as err:   # refusals and failures are remembered too (feedback for the agents)
        _append_ledger(ctx, {**base, "status": "failed", "error": f"{type(err).__name__}: {err}"})
        raise ToolError(f"{label} failed: {type(err).__name__}: {err}") from err

    md = res.metadata
    _append_ledger(ctx, {**base, "status": "ok", "reportable": md["reportable"],
                         "results_path": str(res.results_path), "metadata_path": str(res.metadata_path),
                         "n_rows": md["output"]["n_rows"], "validation": "passed_at_run_time"})
    return {"label": label, "status": "ok", "mode": mode, "reportable": md["reportable"],
            "warning": md["warning"], "n_rows": md["output"]["n_rows"],
            "replication_seeds": md["replication_seeds"], "annual_budget_mad": md["annual_budget_mad"],
            "results_path": str(res.results_path), "metadata_path": str(res.metadata_path)}


def list_runs(ctx: ToolContext) -> list[dict]:
    """Every recorded attempt, oldest first (the run registry)."""
    return _read_ledger(ctx)


def get_budget_account(ctx: ToolContext, label: str, scenario_id: str, run_id: str = "R1") -> dict:
    """Budget accounting and allocation diagnostics for one scenario of one replication (from run_metadata)."""
    e = _entry(ctx, label)
    if e["status"] != "ok":
        raise ToolError(f"{label} did not complete ({e.get('error')})")
    if scenario_id not in SCENARIO_IDS:
        raise ToolError(f"scenario_id must be one of {SCENARIO_IDS}")
    with open(e["metadata_path"], encoding="utf-8") as f:
        md = json.load(f)
    if run_id not in md["runs"]:
        raise ToolError(f"unknown replication {run_id!r}; available: {sorted(md['runs'])}")
    if scenario_id not in md["runs"][run_id]["scenarios"]:
        raise ToolError(f"scenario {scenario_id} was not run in {label}")
    info = md["runs"][run_id]["scenarios"][scenario_id]
    return {"label": label, "run_id": run_id, "scenario_id": scenario_id, "reportable": md["reportable"],
            "budget_account": info["budget_account"], "diagnostics": info["diagnostics"]}


def validate_output(ctx: ToolContext, label: str) -> dict:
    """Re-check the saved simulation_results file with Person 1's validator (not the in-memory data)."""
    e = _entry(ctx, label)
    if e["status"] != "ok":
        raise ToolError(f"{label} did not complete ({e.get('error')})")
    sim = pd.read_csv(e["results_path"], dtype={"household_id": str, "run_id": str, "scenario_id": str})
    pop = pd.read_csv(e["population_path"], dtype={"household_id": str})
    try:
        _load_validator()(sim, pop)
    except ValueError as err:
        return {"label": label, "passed": False, "problems": str(err)}
    return {"label": label, "passed": True, "n_rows": int(len(sim)),
            "replications": sorted(sim["run_id"].unique().tolist())}


def read_assumptions(ctx: ToolContext) -> str:
    """The model assumptions and pending-decisions register (what is a placeholder, what is decided)."""
    if not ctx.assumptions_path.exists():
        raise ToolError("assumptions file not found")
    return ctx.assumptions_path.read_text(encoding="utf-8")
