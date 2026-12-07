from pathlib import Path

from src.simulation import paths


def touch(p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x", encoding="utf-8")


def test_nothing_found_gives_none(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert paths.real_population() is None and paths.sensitivity_dir() is None


def test_versioned_copy_is_used_on_a_fresh_clone(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    touch(tmp_path / "analyse_population/data/processed/population.csv")
    (tmp_path / "analyse_population/data/processed/sensitivity").mkdir(parents=True)
    assert paths.real_population() == "analyse_population/data/processed/population.csv"
    assert paths.sensitivity_dir() == "analyse_population/data/processed/sensitivity"


def test_local_working_copy_wins_when_both_exist(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    touch(tmp_path / "analyse_population/data/processed/population.csv")
    touch(tmp_path / "data/processed/population.csv")
    (tmp_path / "data/processed/sensitivity").mkdir(parents=True)
    (tmp_path / "analyse_population/data/processed/sensitivity").mkdir(parents=True)
    assert paths.real_population() == "data/processed/population.csv"
    assert paths.sensitivity_dir() == "data/processed/sensitivity"
