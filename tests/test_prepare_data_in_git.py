import hashlib
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("prep", Path(__file__).resolve().parents[1] / "tools" / "prepare_data_in_git.py")
prep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prep)


def setup(tmp_path):
    root = tmp_path
    (root / "data/processed/sensitivity").mkdir(parents=True)
    (root / "data/processed/population.csv").write_bytes(b"a,b\r\n1,2\r\n")              # canonical = CRLF
    (root / "data/processed/sensitivity/population_pauvre_seul.csv").write_bytes(b"a\r\n1\r\n")
    pdir = root / "analyse_population/data"
    (pdir / "processed/sensitivity").mkdir(parents=True)
    (pdir / "raw/encdm_2014").mkdir(parents=True)
    (pdir / "processed/population.csv").write_bytes(b"a,b\n1,2\n")                       # his LF copy
    (pdir / "raw/encdm_2014/x.sav").write_bytes(b"\x00\x01")
    return root


def test_attributes_exact_copies_sums_and_readme(tmp_path):
    root = setup(tmp_path)
    prep.prepare(root, log=lambda *_: None)
    assert "*.csv -text" in (root / ".gitattributes").read_bytes().decode("utf-8") and "*.sav binary" in (root / ".gitattributes").read_bytes().decode("utf-8")
    assert (root / "analyse_population/data/processed/population.csv").read_bytes() == b"a,b\r\n1,2\r\n"
    assert (root / "analyse_population/data/processed/sensitivity/population_pauvre_seul.csv").exists()
    sums = (root / "analyse_population/data/SHA256SUMS.txt").read_bytes().decode("utf-8")
    assert hashlib.sha256(b"a,b\r\n1,2\r\n").hexdigest() in sums and "raw/encdm_2014/x.sav" in sums
    assert "## Données" in (root / "README.md").read_bytes().decode("utf-8")
    for name in (".gitattributes", "analyse_population/data/SHA256SUMS.txt"):
        assert b"\r" not in (root / name).read_bytes()                   # LF only, on every platform


def test_running_twice_changes_nothing_more(tmp_path):
    root = setup(tmp_path)
    prep.prepare(root, log=lambda *_: None)
    first = ((root / ".gitattributes").read_bytes().decode("utf-8"), (root / "README.md").read_bytes().decode("utf-8"),
             (root / "analyse_population/data/SHA256SUMS.txt").read_bytes().decode("utf-8"))
    prep.prepare(root, log=lambda *_: None)
    assert first == ((root / ".gitattributes").read_bytes().decode("utf-8"), (root / "README.md").read_bytes().decode("utf-8"),
                     (root / "analyse_population/data/SHA256SUMS.txt").read_bytes().decode("utf-8"))


def test_without_his_folder_only_attributes_and_readme(tmp_path):
    (tmp_path / "data/processed").mkdir(parents=True)
    msgs = []
    prep.prepare(tmp_path, log=msgs.append)
    assert (tmp_path / ".gitattributes").exists() and any("merge Person 1" in m for m in msgs)


def test_readme_keeps_its_own_line_endings_and_utf8(tmp_path):
    (tmp_path / "data/processed").mkdir(parents=True)
    (tmp_path / "README.md").write_bytes("# Projet\r\nTexte é\r\n".encode("utf-8"))
    prep.prepare(tmp_path, log=lambda *_: None)
    raw = (tmp_path / "README.md").read_bytes()
    assert raw.count(b"\n") == raw.count(b"\r\n") and "Données".encode("utf-8") in raw and "Texte é".encode("utf-8") in raw
