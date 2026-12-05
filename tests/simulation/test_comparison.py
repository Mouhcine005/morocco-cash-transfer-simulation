"""Tests for src/simulation/comparison.py (viewer model). Placeholders only, mock population."""
import numpy as np
import pytest

from src.simulation.comparison import MOCK_PATH, ComparisonModel


def _run(**kw):
    m = ComparisonModel(population_path=MOCK_PATH, **kw)
    while m.running:
        m.step()
    return m


def test_runs_12_months_and_collects_all_reporters():
    m = _run()
    df = m.datacollector.get_model_vars_dataframe()
    assert m.current_month == 12 and m.running is False
    assert df.shape == (12, 16)
    assert {f"{s}_{k}" for s in ("S0", "S1", "S2", "S3")
            for k in ("mean_equiv_consumption", "share_below_line", "poverty_gap", "transfers_paid")} == set(df.columns)
    assert df.notna().all().all()


def test_extra_step_is_harmless():
    m = _run()
    m.step()
    assert m.current_month == 12


def test_shocks_matched_across_scenarios():
    m = ComparisonModel(population_path=MOCK_PATH)
    base = m.scenario_models["S0"].shocks
    for sid in ("S1", "S2", "S3"):
        assert np.array_equal(m.scenario_models[sid].shocks, base)


def test_s0_pays_nothing_others_within_budget():
    m = _run(budget_fraction=0.01)
    df = m.datacollector.get_model_vars_dataframe()
    assert (df["S0_transfers_paid"] == 0).all()
    for sid in ("S1", "S2", "S3"):
        assert df[f"{sid}_transfers_paid"].sum() <= m.annual_budget * (1 + 1e-9)


def test_same_seed_same_curves_other_seed_differs():
    a = _run(seed=3).datacollector.get_model_vars_dataframe()
    b = _run(seed=3).datacollector.get_model_vars_dataframe()
    c = _run(seed=4).datacollector.get_model_vars_dataframe()
    assert a.equals(b)
    assert not a.equals(c)


def test_budget_table_and_mock_flag():
    m = _run()
    rows = m.budget_table()
    assert [r["scenario"] for r in rows] == ["S0", "S1", "S2", "S3"]
    assert m.using_mock is True


def test_viewer_app_builds():
    pytest.importorskip("solara")
    import importlib.util
    import solara
    spec = importlib.util.spec_from_file_location("viz_app", "src/visualization/app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    box, rc = solara.render(mod.page, handle_error=False)
    rc.close()


def test_s3_gap_closure_with_share_below_one_never_moves_households_over_the_line():
    """Consequence of the placeholder design (share < 1): S3 headcount equals S0, but its gap is smaller."""
    m = _run(share=0.75)
    df = m.datacollector.get_model_vars_dataframe()
    assert np.allclose(df["S3_share_below_line"], df["S0_share_below_line"])
    assert (df["S3_poverty_gap"] < df["S0_poverty_gap"]).all()
