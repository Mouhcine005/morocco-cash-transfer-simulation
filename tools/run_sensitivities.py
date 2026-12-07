"""Run the documented sensitivities (D9 budget, D11 share, S3 gross-up) in report mode, validate each file with
Person 1's validator and zip everything for the Drive.

From the repo root, venv active:
    python tools/run_sensitivities.py                      # the 4 sensitivities, 3 replications each (D13)
    python tools/run_sensitivities.py --only s3_grossup --replications 1      # quick test
Output: outputs/final/simulation_results_<tag>.csv + run_metadata_<tag>.json, and
        outputs/delivery/p2_sensitivities_<n>rep.zip (upload this one).
"""
import argparse
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.simulation import paths, sensitivities  # noqa: E402
from src.simulation.consumption import load_consumption_config  # noqa: E402
from src.simulation.population_loader import load_population  # noqa: E402
from src.simulation.runner import run_experiment  # noqa: E402
from src.simulation.scenarios import load_scenario_config  # noqa: E402
from src.simulation.shocks import load_shock_config  # noqa: E402


def validate(results: Path, population: str) -> str:
    done = subprocess.run([sys.executable, "tools/p1/check_output.py", str(results), population],
                          capture_output=True, text=True)
    return "OK" if done.returncode == 0 and done.stdout.startswith("OK") else (done.stdout + done.stderr).strip()[:300]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="+", choices=sensitivities.NAMES, default=list(sensitivities.NAMES))
    ap.add_argument("--replications", type=int, default=3)
    ap.add_argument("--base-seed", type=int, default=21)
    ap.add_argument("--population", default=paths.real_population() or "data/processed/population.csv")
    ap.add_argument("--out-dir", default="outputs/final")
    ap.add_argument("--delivery-dir", default="outputs/delivery")
    args = ap.parse_args(argv)

    pop = load_population(args.population)
    scn = load_scenario_config("configs/scenarios.yaml")
    shk = load_shock_config("configs/shocks.yaml")
    con = load_consumption_config("configs/consumption.yaml")
    rows, files = [], []
    for name in args.only:
        scn2, con2, info = sensitivities.build(name, scn, con)
        res = run_experiment(pop, scn2, shk, con2, n_replications=args.replications, base_seed=args.base_seed,
                             mode="report", target="eligible", out_dir=args.out_dir, population_path=args.population,
                             extra_metadata={"sensitivity": info}, run_tag=name)
        verdict = validate(Path(res.results_path), args.population)
        sc = next(iter(res.metadata["runs"].values()))["scenarios"]
        util = {s: sc[s]["budget_account"]["budget_utilization"] for s in ("S1", "S2", "S3")}
        rows.append((name, info["changed"], res.metadata["output"]["n_rows"], verdict, util))
        files += [Path(res.results_path), Path(res.metadata_path)]
        print(f"{name}: {verdict}  rows={rows[-1][2]}  changed={info['changed']}  "
              f"utilization S1={util['S1']:.4f} S2={util['S2']:.4f} S3={util['S3']:.4f}")

    out = Path(args.delivery_dir)
    out.mkdir(parents=True, exist_ok=True)
    zip_path = out / f"p2_sensitivities_{args.replications}rep.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in files:
            z.write(f, f.name)
    good = all(r[3] == "OK" for r in rows)
    print(f"\n{'ALL OK' if good else 'CHECK THE LINES ABOVE'} -> {zip_path} ({zip_path.stat().st_size / 1e6:.1f} MB)")
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main())
