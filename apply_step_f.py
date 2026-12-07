"""Step (f): clean-clone paths, dashboard defaults for Person 1's layout, README, tests fixed.

From the repo root, after unzipping the step (f) files (Expand-Archive ... -Force):
    python apply_step_f.py
ATOMIC: every edit is checked first; if any expected text is missing nothing is changed and the script says which
file differs. README.md is replaced only if it is still the old one (it contains "to be created").
"""
import sys
from pathlib import Path

if not Path("src/dashboard/data.py").exists() or not Path("README.new.md").exists():
    sys.exit("Run this from the repo root, after unzipping the step (f) files.")

POP_IMPORT = "from src.simulation.population_loader import load_population  # noqa: E402\n"
EDITS = {
    "src/agent_tools/core.py": [
        ("from src.simulation.runner import _load_validator, run_experiment\n",
         "from src.simulation import paths\nfrom src.simulation.runner import _load_validator, run_experiment\n"),
        ('REAL_POPULATION = "data/processed/population.csv"\n',
         'REAL_POPULATION = paths.real_population() or "data/processed/population.csv"   # local copy, else the versioned one\n'),
        ('SENSITIVITY_DIR = "data/processed/sensitivity"\n',
         'SENSITIVITY_DIR = paths.sensitivity_dir() or "data/processed/sensitivity"\n'),
    ],
    "tools/run_experiment.py": [
        (POP_IMPORT, "from src.simulation import paths  # noqa: E402\n" + POP_IMPORT),
        ('ap.add_argument("--population", default="data/processed/population.csv")',
         'ap.add_argument("--population", default=paths.real_population() or "data/processed/population.csv")'),
    ],
    "tools/run_sensitivities.py": [
        ("from src.simulation import sensitivities  # noqa: E402\n",
         "from src.simulation import paths, sensitivities  # noqa: E402\n"),
        ('ap.add_argument("--population", default="data/processed/population.csv")',
         'ap.add_argument("--population", default=paths.real_population() or "data/processed/population.csv")'),
    ],
    "src/dashboard/data.py": [
        ('    inside = root / "analyse_population" / "data" / "processed"\n'
         '    return inside if (inside / "scenario_metrics.csv").exists() else root / "data" / "processed"\n',
         '    candidates = [root / "analyse_population" / "resultats",                 # Person 1\'s published results\n'
         '                  root / "analyse_population" / "data" / "processed",\n'
         '                  root / "data" / "processed"]\n'
         '    return next((c for c in candidates if (c / "scenario_metrics.csv").exists()), candidates[-1])\n'),
    ],
    "tests/dashboard/helpers.py": [
        ('def make_exports(folder: Path, mode: str = "réel", with_groups=True, with_variants=True) -> Path:',
         'def make_exports(folder: Path, mode: str = "réel", with_groups=True, with_variants=True,\n'
         '                 variants_dir: str = "sensitivity") -> Path:'),
        ('        (folder / "sensitivity").mkdir(exist_ok=True)\n', '        (folder / variants_dir).mkdir(exist_ok=True)\n'),
        ('.to_csv(folder / "sensitivity" / "comparison_variants.csv", index=False)',
         '.to_csv(folder / variants_dir / "comparison_variants.csv", index=False)'),
    ],
    "tests/dashboard/test_app.py": [
        ('cards["S1 · même somme"][1] == "−1,40 pt"',
         'cards["S1 · même somme"][1] == "-1,40 pt"      # ASCII hyphen: Streamlit reads the sign of a delta from it\n'
         '    assert cards["S3 · ciblage des pauvres"][1] == "0,00 pt"      # unchanged headcount: no arrow colour'),
    ],
    ".gitignore": [
        ("# Real data derived from restricted/unconfirmed-licence sources: never commit\n"
         "# (Master Doc section 10). Mock fixtures in data/mock/ and contracts/ ARE committed.\n",
         "# Local working copies of the ENCDM-derived data at the repo root stay out of git. The versioned, byte-exact\n"
         "# copies live in analyse_population/data/ (see README, \"Données\"). Mock fixtures in data/mock/ and contracts/\n"
         "# ARE committed.\n"),
    ],
}
APPENDS = {
    "tests/dashboard/test_data.py": '''

def test_default_data_dir_prefers_person_1_published_results(tmp_path, monkeypatch):
    monkeypatch.delenv("DASHBOARD_DATA_DIR", raising=False)
    make_exports(tmp_path / "analyse_population/data/processed")
    make_exports(tmp_path / "analyse_population/resultats", variants_dir="variantes")
    assert D.default_data_dir(tmp_path) == tmp_path / "analyse_population/resultats"


def test_variants_are_found_in_either_layout(tmp_path):
    for sub, name in (("sensitivity", "a"), ("variantes", "b")):
        out = D.load_exports(make_exports(tmp_path / name, variants_dir=sub))
        assert out["variants"] is not None and "variants" not in out["missing"]
''',
}


def read(p: Path):
    """(text with LF, line ending of the file): files keep their own line endings."""
    raw = p.read_bytes().decode("utf-8")
    return raw.replace("\r\n", "\n"), ("\r\n" if "\r\n" in raw else "\n")


def main() -> int:
    new, eols = {}, {}
    for path, pairs in EDITS.items():
        p = Path(path)
        if not p.exists():
            print(f"NOTHING CHANGED. {path} does not exist.")
            return 1
        text, eols[path] = read(p)
        for old, repl in pairs:
            if text.count(old) != 1:
                print(f"NOTHING CHANGED. {path}: expected exactly one match, found {text.count(old)} for:\n{old}\n"
                      "This file differs from the one the package was built on: send it to Claude.")
                return 1
            text = text.replace(old, repl)
        new[path] = text
    for path, extra in APPENDS.items():
        p = Path(path)
        if not p.exists():
            print(f"NOTHING CHANGED. {path} does not exist.")
            return 1
        text, eols[path] = read(p)
        new[path] = text.rstrip("\n") + "\n" + extra
    readme = Path("README.md")
    old_readme = readme.read_bytes().decode("utf-8") if readme.exists() else ""
    replace_readme = "to be created" in old_readme or not old_readme
    if not replace_readme and "<!-- data-section -->" not in old_readme:
        print("NOTHING CHANGED. README.md is not the old stub and has no data section: not replacing it. "
              "Send it to Claude if you want it merged.")
        return 1
    for path, text in new.items():
        Path(path).write_bytes(text.replace("\n", eols[path]).encode("utf-8"))
        print("edited", path)
    if replace_readme:
        readme.write_bytes(Path("README.new.md").read_bytes())
        print("README.md replaced")
    Path("README.new.md").unlink()
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
