import json
from pathlib import Path

import pandas as pd
import pytest

from src.dashboard import data as D
from tests.dashboard.helpers import make_exports


@pytest.fixture
def ex(tmp_path):
    return D.load_exports(make_exports(tmp_path / "proc"))


def test_french_formatting():
    assert D.fr(12345.678) == "12\u202f345,68" and D.fr_pct(0.05028) == "5,03 %"
    assert D.fr_signed(-1.384) == "−1,38" and D.fr_signed(2.0) == "+2,00" and D.fr_signed(0.0) == "0,00"


def test_load_exports_reports_missing_files(tmp_path):
    folder = make_exports(tmp_path / "p", with_groups=False, with_variants=False)
    out = D.load_exports(folder)
    assert out["groups"] is None and out["variants"] is None and "groups" in out["missing"]
    assert D.load_exports(tmp_path / "nothing")["scenario"] is None


def test_scenario_stats_mean_min_max_over_replications(ex):
    s = D.scenario_stats(ex["scenario"], "poverty_headcount", "personne")
    assert s.loc["S0", "mean"] == pytest.approx(0.0505) and s.loc["S0", "min"] == pytest.approx(0.050)
    assert s.loc["S0", "max"] == pytest.approx(0.051) and s.loc["S0", "n_runs"] == 2 and s.loc["S0", "basis"] == "personne"


def test_basis_choice_and_fallback(ex):
    assert D.pick_basis(ex["scenario"], "gini", "ménage")[1] == "ménage"
    assert D.pick_basis(ex["scenario"], "budget_utilization", "personne")[1] == "ménage (poids ménage x taille)"
    assert D.pick_basis(ex["scenario"], "unknown")[1] is None


def test_overview_differences_are_computed_from_the_means(ex):
    t = D.overview_table(ex["scenario"], "personne")
    assert t.loc["S1", "poverty_headcount_vs_S0"] == pytest.approx(0.0365 - 0.0505)
    assert t.loc["S3", "poverty_gap_rel_vs_S0"] == pytest.approx(0.0035 / 0.0105 - 1)
    assert t.loc["S0", "poverty_headcount_vs_S0"] == 0


def test_headline_sentences_flag_the_unchanged_headcount_of_s3(ex):
    t = D.overview_table(ex["scenario"], "personne")
    text = "\n".join(D.headline_sentences(t, consumed_share=0.75))
    assert "S1 · même somme" in text and "3,65 %" in text
    assert "S3 · ciblage des pauvres ne modifie pas le taux de pauvreté" in text and "0,75" in text
    assert D.headline_sentences(pd.DataFrame()) == []


def test_targeting_table_has_the_budget_use(ex):
    t = D.targeting_table(ex["scenario"])
    assert t.loc["S3", "budget_utilization"] == pytest.approx(0.488) and t.loc["S1", "budget_utilization"] == 1.0


def test_group_stats_flags_small_groups(ex):
    urban = D.group_stats(ex["groups"], "urban_rural", "poverty_headcount")
    assert set(urban["subgroup_value"]) == {"urbain", "rural"} and not urban["low_sample"].any()
    region = D.group_stats(ex["groups"], "region", "poverty_headcount")
    assert region["low_sample"].all()
    assert D.group_stats(ex["groups"], "region", "gini").empty


def test_variants_best_scenario_changes_with_the_population(ex):
    v = ex["variants"]
    assert D.variant_table(v, "poverty_gap").loc["S1", "pauvre_seul"] == pytest.approx(0.0022)
    assert D.best_scenario_per_variant(v) == {"base": "S3", "pauvre_seul": "S1"}


def test_reports_handoffs_and_parameters(tmp_path):
    root = tmp_path
    (root / "outputs/orchestration/run_0005").mkdir(parents=True)
    (root / "outputs/orchestration/run_0005/report.md").write_text("# R", encoding="utf-8")
    (root / "outputs/orchestration/memory.jsonl").write_text(
        json.dumps({"at": "t", "from": "analyste", "status": "ok", "run_label": "run_0005", "note": "n"}) + "\n{bad json\n",
        encoding="utf-8")
    assert [r[0] for r in D.list_reports(root)] == ["run_0005"]
    h = D.read_handoffs(root)
    assert list(h["from"]) == ["analyste"] and D.list_reports(tmp_path / "none") == []
    assert D.load_parameters(root) == {"scenarios": None, "shocks": None, "consumption": None}
    rows = dict(D.parameters_rows(D.load_parameters(Path(__file__).resolve().parents[2])))
    assert rows["Statut des paramètres"] == "approved" and rows["Part du transfert consommée"] == "0,75"
    assert rows["Règle S3"] == "gap_closure" and rows["Chocs : taille (part de la consommation de base)"] == "5 % à 20 %"


def test_default_data_dir_order(tmp_path, monkeypatch):
    monkeypatch.delenv("DASHBOARD_DATA_DIR", raising=False)
    assert D.default_data_dir(tmp_path) == tmp_path / "data" / "processed"
    make_exports(tmp_path / "analyse_population/data/processed")
    assert D.default_data_dir(tmp_path) == tmp_path / "analyse_population/data/processed"
    monkeypatch.setenv("DASHBOARD_DATA_DIR", "/x")
    assert D.default_data_dir(tmp_path) == Path("/x")


def test_default_data_dir_prefers_person_1_published_results(tmp_path, monkeypatch):
    monkeypatch.delenv("DASHBOARD_DATA_DIR", raising=False)
    make_exports(tmp_path / "analyse_population/data/processed")
    make_exports(tmp_path / "analyse_population/resultats", variants_dir="variantes")
    assert D.default_data_dir(tmp_path) == tmp_path / "analyse_population/resultats"


def test_variants_are_found_in_either_layout(tmp_path):
    for sub, name in (("sensitivity", "a"), ("variantes", "b")):
        out = D.load_exports(make_exports(tmp_path / name, variants_dir=sub))
        assert out["variants"] is not None and "variants" not in out["missing"]
