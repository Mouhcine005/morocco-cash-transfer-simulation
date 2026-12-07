"""Run the Streamlit app headless (no browser) on a synthetic export folder."""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")
from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.dashboard.helpers import make_exports  # noqa: E402

APP = str(Path(__file__).resolve().parents[2] / "src" / "dashboard" / "app.py")


def run_app(folder, monkeypatch):
    monkeypatch.setenv("DASHBOARD_DATA_DIR", str(folder))
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    return at


def test_app_shows_scenarios_without_error(tmp_path, monkeypatch):
    at = run_app(make_exports(tmp_path / "p"), monkeypatch)
    assert not at.exception
    assert [t.label for t in at.tabs][0] == "Vue d'ensemble" and len(at.tabs) == 6
    cards = {m.label: (m.value, m.delta) for m in at.metric}
    assert cards["S0 · aucun transfert"][0] == "5,05 %" and cards["S1 · même somme"][1] == "-1,40 pt"      # ASCII hyphen: Streamlit reads the sign of a delta from it
    assert cards["S3 · ciblage des pauvres"][1] == "0,00 pt"      # unchanged headcount: no arrow colour
    assert any("ne modifie pas le taux de pauvreté" in m.value for m in at.markdown)
    assert any("pauvre_seul : S1" in m.value for m in at.markdown)          # best scenario per variant, from the data


def test_app_warns_when_exports_are_not_real_results(tmp_path, monkeypatch):
    at = run_app(make_exports(tmp_path / "p", mode="démonstration"), monkeypatch)
    assert any("pas des résultats réels" in w.value for w in at.warning)


def test_app_explains_a_missing_folder_instead_of_crashing(tmp_path, monkeypatch):
    at = run_app(tmp_path / "empty", monkeypatch)
    assert not at.exception and any("introuvable" in e.value for e in at.error)


def test_app_survives_missing_optional_files(tmp_path, monkeypatch):
    at = run_app(make_exports(tmp_path / "p", with_groups=False, with_variants=False), monkeypatch)
    assert not at.exception and any("absent" in i.value for i in at.info)
