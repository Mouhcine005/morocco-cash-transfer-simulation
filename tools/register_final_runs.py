"""Step (b): run the four final runs through the agents' tool layer (report mode) so that the run registry
(outputs/runs/registry.jsonl) holds them, validate each with Person 1's validator, and check that the files are
identical to the ones produced earlier by tools/run_experiment.py (outputs/final/).

Usage (repo root, venv active):
    python tools/register_final_runs.py
    python tools/register_final_runs.py --main-reps 1 --replay-reps 1     # quick test only

Report mode takes budget and share from the approved configs; the values passed below are ignored by the runner.
"""
import argparse
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.agent_tools import core  # noqa: E402

VARIANTS = ("pauvre_seul", "dam_sans_g9", "calage_taille")
BASE_SEED = 21


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--main-reps", type=int, default=10)
    ap.add_argument("--replay-reps", type=int, default=3)
    ap.add_argument("--final-dir", default="outputs/final", help="earlier CLI outputs to compare with")
    args = ap.parse_args()

    ctx = core.ToolContext()
    print(f"registry: {ctx.registry} ({len(core.list_runs(ctx))} entries before)")
    jobs = [(None, args.main_reps)] + [(v, args.replay_reps) for v in VARIANTS]
    rows = []
    for variant, reps in jobs:
        t0 = time.time()
        res = core.run_scenario(ctx, 0.005, 0.75, reps, BASE_SEED, "eligible", "report", variant)
        check = core.validate_output(ctx, res["label"])
        name = "simulation_results.csv" if variant is None else f"simulation_results_{variant}.csv"
        earlier = Path(args.final_dir) / name
        if earlier.exists():
            same = "IDENTICAL" if sha256(earlier) == sha256(res["results_path"]) else "DIFFERENT"
        else:
            same = "no earlier file"
        rows.append((res["label"], variant or "base", reps, res["reportable"], check["passed"], same,
                     round(time.time() - t0)))
        print(f"{res['label']}  variant={variant or 'base'}  reps={reps}  reportable={res['reportable']}  "
              f"validated={check['passed']}  vs {args.final_dir}: {same}  ({rows[-1][-1]} s)")
        if not check["passed"]:
            print("  problems:", check.get("problems"))

    ok = all(r[3] and r[4] and r[5] in ("IDENTICAL", "no earlier file") for r in rows)
    print("ALL OK" if ok else "CHECK THE LINES ABOVE")


if __name__ == "__main__":
    main()
