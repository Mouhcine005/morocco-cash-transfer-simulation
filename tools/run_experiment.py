"""Run the experiment (Step 11): replications x S0-S3 -> simulation_results + run_metadata.

Usage (from the repo root, venv active), one line:
    python tools/run_experiment.py --budget-fraction 0.005 --share 0.75 --replications 3 --base-seed 21
    python tools/run_experiment.py --population data/mock/population_mock.csv --budget-fraction 0.01 --share 0.75 --replications 2 --base-seed 7 --out-dir outputs/dev_mock

Dev mode (default) accepts the placeholders and writes files with the suffix _dev:
the numbers are NOT results. Report mode (--mode report) refuses anything not approved.
Then check the file with Person 1's validator:
    python tools/p1/check_output.py outputs/dev/simulation_results_dev.csv data/processed/population.csv
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.simulation.consumption import load_consumption_config  # noqa: E402
from src.simulation import paths  # noqa: E402
from src.simulation.population_loader import load_population  # noqa: E402
from src.simulation.runner import run_experiment  # noqa: E402
from src.simulation.scenarios import annual_budget_from_fraction, load_scenario_config  # noqa: E402
from src.simulation.shocks import load_shock_config  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--population", default=paths.real_population() or "data/processed/population.csv")
    ap.add_argument("--mode", choices=["dev", "report"], default="dev")
    ap.add_argument("--replications", type=int, required=True)
    ap.add_argument("--base-seed", type=int, required=True)
    ap.add_argument("--budget-fraction", type=float, help="DEV: budget as a fraction of weighted annual consumption")
    ap.add_argument("--budget", type=float, help="DEV: annual budget in MAD (weighted national basis)")
    ap.add_argument("--share", type=float, help="DEV: share of each transfer consumed")
    ap.add_argument("--target", choices=["eligible", "pauvre_only"], default="eligible")
    ap.add_argument("--out-dir", default="outputs/dev")
    ap.add_argument("--variant", choices=["pauvre_seul", "dam_sans_g9", "calage_taille", "enfants_18"],
                    help="name of the population variant used (recorded in run_metadata, added to the file names)")
    args = ap.parse_args()

    if args.budget is not None and args.budget_fraction is not None:
        raise SystemExit("give --budget or --budget-fraction, not both")
    pop = load_population(args.population)
    scn = load_scenario_config("configs/scenarios.yaml")
    shk = load_shock_config("configs/shocks.yaml")
    con = load_consumption_config("configs/consumption.yaml")

    budget, extra = args.budget, {}
    if args.budget_fraction is not None:
        budget = annual_budget_from_fraction(pop, args.budget_fraction)
        extra["budget_fraction_of_weighted_annual_consumption"] = args.budget_fraction

    res = run_experiment(
        pop, scn, shk, con, n_replications=args.replications, base_seed=args.base_seed, mode=args.mode,
        annual_budget=budget, share=args.share, target=args.target, out_dir=args.out_dir,
        population_path=args.population, extra_metadata=extra or None,
        population_variant=args.variant,
    )
    md = res.metadata
    print(f"mode={md['mode']} reportable={md['reportable']} rows={md['output']['n_rows']}")
    if md["warning"]:
        print("WARNING:", md["warning"])
    print("seeds:", md["replication_seeds"])
    first = next(iter(md["runs"].values()))["scenarios"]
    for sid, info in first.items():
        acc = info["budget_account"]
        util = "-" if acc is None else f"{acc['budget_utilization']:.4f}"
        print(f"  {sid}: recipients={info['diagnostics']['n_recipients']} utilization={util}")
    print("written:", res.results_path, "and", res.metadata_path)


if __name__ == "__main__":
    main()
