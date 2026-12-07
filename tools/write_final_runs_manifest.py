"""Write docs/final_runs.md: which files are the final runs, how they were produced, and their SHA-256.

From the repo root, after the final runs (outputs/final/run_metadata*.json exist):
    python tools/write_final_runs_manifest.py [--final-dir outputs/final] [--out docs/final_runs.md]
Reads only the run_metadata files and hashes the result files; nothing is typed by hand.
"""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _commit() -> str:
    try:
        done = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10)
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def label_of(meta: dict) -> str:
    sens = (meta.get("extra") or {}).get("sensitivity")
    if sens:
        return f"sensibilité `{sens['name']}`"
    variant = (meta.get("population") or {}).get("variant", "base")
    return "run principal" if variant == "base" else f"rejeu `{variant}`"


def build_manifest(final_dir: Path, commit: str = "") -> str:
    rows, first = [], None
    for meta_path in sorted(Path(final_dir).glob("run_metadata*.json")):
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        first = first or meta
        recorded = Path(meta["output"]["simulation_results"])
        beside = Path(final_dir) / recorded.name          # the folder being documented comes first
        results = beside if beside.exists() else recorded
        digest = sha256(results) if results.exists() else "fichier absent"
        sens = (meta.get("extra") or {}).get("sensitivity") or {}
        changed = ", ".join(f"{k} = {v}" for k, v in (sens.get("changed") or {}).items()) or "—"
        rows.append((label_of(meta), results.name, meta["n_replications"], meta["output"]["n_rows"],
                     (meta.get("population") or {}).get("sha256", "?")[:12], changed, digest))
    if not rows:
        raise SystemExit(f"Aucun run_metadata*.json dans {final_dir}")
    base_cfg = first["configs"]
    lines = ["# Runs finaux", "",
             "Fichier généré par `tools/write_final_runs_manifest.py` : les valeurs viennent des `run_metadata*.json`.",
             "", f"- Mode : `{first['mode']}` · reportable : `{first['reportable']}`"
             + (f" · commit du dépôt : `{commit}`" if commit else ""),
             f"- Budget annuel commun : {first['annual_budget_mad']:,.2f} MAD ({first['budget_basis']})",
             f"- Part du transfert consommée : {first['transfer_consumption_share']}",
             f"- Graine de base : {first['base_seed']} · mois : {first['n_months']} · scénarios : {', '.join(first['scenarios'])}",
             f"- Chocs : probabilité {base_cfg['shocks']['monthly_probability']}, taille "
             f"{base_cfg['shocks']['size_fraction_min']} à {base_cfg['shocks']['size_fraction_max']} de la consommation de base",
             f"- S2 : `{base_cfg['scenarios']['s2_formula']}` · S3 : `{base_cfg['scenarios']['s3_mode']}` "
             f"(multiple {base_cfg['scenarios']['s3_gap_multiple']} dans le run principal)",
             "", "| Run | Fichier de résultats | Réplications | Lignes | Population (SHA-256, début) | Paramètre modifié | SHA-256 du fichier |",
             "|---|---|---|---|---|---|---|"]
    lines += [f"| {a} | `{b}` | {c} | {d:,} | `{e}` | {f} | `{g}` |" for a, b, c, d, e, f, g in rows]
    lines += ["", "Les sensibilités ne changent qu'un paramètre (colonne « Paramètre modifié ») ; `s3_grossup` a été choisie "
              "après avoir constaté que S3 ne modifie pas le taux de pauvreté : sensibilité a posteriori, pas un remplacement de D10."]
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--final-dir", default="outputs/final")
    ap.add_argument("--out", default="docs/final_runs.md")
    args = ap.parse_args(argv)
    text = build_manifest(Path(args.final_dir), _commit())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(text.encode("utf-8"))
    print(f"{out} written ({text.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
