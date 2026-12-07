"""Prepare the ENCDM-derived data for the public repo, byte-exact (Step: data in git).

What it does (nothing is committed unless you pass --commit):
  1. .gitattributes: `*.csv -text` and `*.sav binary`, so git never rewrites line endings (the hashes in
     run_metadata and in Person 1's JSON files are CRLF hashes).
  2. If analyse_population/data/processed exists: copies the canonical files (data/processed/population.csv and
     data/processed/sensitivity/population_*.csv of THIS machine) over his LF copies when their bytes differ.
  3. Writes analyse_population/data/SHA256SUMS.txt (population, variants, person weights, raw files) so anyone can
     check a download.
  4. Adds a "Données" section to README.md (once) with the source and the conditions of use.
From the repo root:  python tools/prepare_data_in_git.py [--commit]
"""
import argparse
import hashlib
import shutil
import subprocess
from pathlib import Path

ATTRIBUTES = ["*.csv -text", "*.sav binary"]
MARKER = "<!-- data-section -->"
README_SECTION = f"""
{MARKER}
## Données

Enquête Nationale sur la Consommation et les Dépenses des Ménages (ENCDM) 2014, microdonnées anonymisées du
Haut-Commissariat au Plan (HCP), utilisées et redistribuées dans les conditions d'utilisation de la documentation
fournie avec les données. Les fichiers dérivés (`population.csv`, variantes de sensibilité, `person_weights.csv`) sont
construits par `analyse_population/src/population/` à partir de ces microdonnées.

Les fichiers de données sont versionnés **octet pour octet** (`.gitattributes`) : les empreintes SHA-256 de
`analyse_population/data/SHA256SUMS.txt` doivent correspondre à celles de vos copies, et le `sha256` de la population
enregistré dans chaque `run_metadata*.json` est celui de ces fichiers.
"""


def _write_lf(path: Path, text: str) -> None:
    """UTF-8 with LF line endings, whatever the platform (CRLF in .gitattributes or SHA256SUMS causes trouble)."""
    path.write_bytes(text.replace("\r\n", "\n").encode("utf-8"))


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def prepare(root: Path, commit: bool = False, log=print) -> list[str]:
    paths: list[str] = []
    attr = root / ".gitattributes"
    text = attr.read_bytes().decode("utf-8") if attr.exists() else ""
    missing = [line for line in ATTRIBUTES if line not in text.splitlines()]
    if missing:
        _write_lf(attr, text + ("" if text.endswith("\n") or not text else "\n") + "\n".join(missing) + "\n")
        log(f".gitattributes: added {missing}")
    paths.append(".gitattributes")

    pdir = root / "analyse_population"
    if not (pdir / "data" / "processed").exists():
        log("analyse_population/data/processed not found: merge Person 1's branch first, then run this again "
            "(steps 2 and 3 skipped).")
    else:
        canonical = [(root / "data/processed/population.csv", pdir / "data/processed/population.csv")]
        canonical += [(f, pdir / "data/processed/sensitivity" / f.name)
                      for f in sorted((root / "data/processed/sensitivity").glob("population_*.csv"))]
        for src, dst in canonical:
            if not src.exists():
                log(f"  missing on this machine: {src.relative_to(root)} (left as is)")
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() and sha256(dst) == sha256(src):
                log(f"  already exact: {dst.relative_to(root)}")
                continue
            shutil.copy2(src, dst)
            log(f"  copied byte-exact: {dst.relative_to(root)}")
        sums = []
        for base in (pdir / "data" / "processed", pdir / "data" / "raw"):
            for f in sorted(base.rglob("*")):
                if f.is_file() and f.suffix.lower() in (".csv", ".sav", ".xlsx") and f.name != "SHA256SUMS.txt":
                    sums.append(f"{sha256(f)}  {f.relative_to(pdir / 'data').as_posix()}")
        _write_lf(pdir / "data" / "SHA256SUMS.txt", "\n".join(sums) + "\n")
        log(f"analyse_population/data/SHA256SUMS.txt: {len(sums)} files")
        paths += ["analyse_population/data"]

    readme = root / "README.md"
    raw = readme.read_bytes().decode("utf-8") if readme.exists() else ""
    if MARKER not in raw:
        eol = "\r\n" if "\r\n" in raw else "\n"             # keep the README's own line-ending style
        section = README_SECTION.replace("\n", eol)
        readme.write_bytes((raw.rstrip("\r\n") + eol + section).encode("utf-8"))
        log("README.md: added the Données section")
    paths.append("README.md")

    if commit:
        subprocess.run(["git", "add", *paths], cwd=root, check=True)
        subprocess.run(["git", "commit", "-m", "Data in git byte-exact (.gitattributes, SHA256SUMS), source note in README"],
                       cwd=root, check=True)
        log("committed. Push with: git push")
    else:
        log("Nothing committed. To commit these files: git add " + " ".join(paths) + " ; git commit -m \"Data byte-exact\"")
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--commit", action="store_true")
    args = ap.parse_args(argv)
    prepare(Path.cwd(), commit=args.commit)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
