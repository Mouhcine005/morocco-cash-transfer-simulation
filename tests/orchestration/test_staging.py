import json

import pytest

from src.orchestration.staging import StagingError, sha256, stage_run


def make_repo(tmp_path, reportable=True, pop_text="id,x\n1,2\n"):
    repo, p1 = tmp_path / "repo", tmp_path / "p1"
    (repo / "outputs/runs/run_0005").mkdir(parents=True)
    (repo / "data/processed").mkdir(parents=True)
    p1.mkdir()
    (repo / "data/processed/population.csv").write_text(pop_text, encoding="utf-8")
    (repo / "outputs/runs/run_0005/simulation_results.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    meta = {"reportable": reportable, "annual_budget_mad": 123.5,
            "population": {"path": "data/processed/population.csv", "sha256": sha256(repo / "data/processed/population.csv"),
                           "variant": "base"}}
    (repo / "outputs/runs/run_0005/run_metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    entry = {"label": "run_0005", "results_path": "outputs/runs/run_0005/simulation_results.csv",
             "metadata_path": "outputs/runs/run_0005/run_metadata.json"}
    return repo, p1, entry


def test_stages_run_and_population_for_his_tools(tmp_path):
    repo, p1, entry = make_repo(tmp_path)
    s = stage_run(entry, p1, repo)
    assert s.results_rel == "outputs/orchestration/run_0005/simulation_results.csv"
    assert (p1 / s.results_rel).exists() and (p1 / s.metadata_rel).exists()
    assert (p1 / "data/processed/population.csv").exists() and s.annual_budget == 123.5
    assert s.results_sha256 == sha256(p1 / s.results_rel)
    assert stage_run(entry, p1, repo).results_sha256 == s.results_sha256       # idempotent


def test_wrong_population_on_his_side_is_refused(tmp_path):
    repo, p1, entry = make_repo(tmp_path)
    (p1 / "data/processed").mkdir(parents=True)
    (p1 / "data/processed/population.csv").write_text("other\n", encoding="utf-8")
    with pytest.raises(StagingError, match="sha256"):
        stage_run(entry, p1, repo)


def test_non_reportable_run_is_refused(tmp_path):
    repo, p1, entry = make_repo(tmp_path, reportable=False)
    with pytest.raises(StagingError, match="not reportable"):
        stage_run(entry, p1, repo)


def test_missing_files_are_refused(tmp_path):
    repo, p1, entry = make_repo(tmp_path)
    (repo / entry["results_path"]).unlink()
    with pytest.raises(StagingError, match="not found"):
        stage_run(entry, p1, repo)
