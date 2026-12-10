from pathlib import Path

from api.services import results as api_results
from src.dashboard import data as dashboard_data

ROOT = Path(__file__).resolve().parents[2]
EXPORTS = ROOT / "analyse_population" / "resultats"


def test_overview_api_matches_dashboard_aggregations():
    response = api_results.overview(ROOT, "personne")
    scenario = dashboard_data.load_exports(EXPORTS)["scenario"]
    expected = dashboard_data.scenario_stats(scenario, "poverty_headcount", "personne")

    assert response["basis_used"] == "personne"
    assert response["n_runs"] == 10
    assert response["s3_mechanics"]["gap_multiple"] == 1.0
    assert response["s3_mechanics"]["consumed_share"] == 0.75
    assert response["s3_mechanics"]["remaining_shortfall_share"] == 0.25
    assert round(response["s3_mechanics"]["gap_reduction_per_mad"], 4) == 0.75
    for scenario_id, row in expected.iterrows():
        actual = next(item for item in response["metrics"]["poverty_headcount"]
                      if item["scenario_id"] == scenario_id)
        assert actual["mean"] == row["mean"]
        assert actual["min"] == row["min"]
        assert actual["max"] == row["max"]
        assert actual["n_runs"] == row["n_runs"]
    expected_headlines = dashboard_data.headline_sentences(
        dashboard_data.overview_table(scenario, "personne"),
        dashboard_data.load_parameters(ROOT)["consumption"]["transfer_consumption_share"],
    )
    assert response["headlines"] == expected_headlines


def test_targeting_groups_and_variants_match_dashboard_functions():
    scenario = dashboard_data.load_exports(EXPORTS)["scenario"]
    groups = dashboard_data.load_exports(EXPORTS)["groups"]
    variants = dashboard_data.load_exports(EXPORTS)["variants"]

    targeting = api_results.targeting(ROOT, "personne")
    expected_targeting = dashboard_data.targeting_table(scenario, "personne")
    assert targeting["table"] == api_results.frame_records(expected_targeting, index_name="scenario_id")

    actual_groups = api_results.groups(ROOT, "region", "poverty_headcount", "personne")["rows"]
    expected_groups = dashboard_data.group_stats(groups, "region", "poverty_headcount", "personne")
    assert actual_groups == api_results.frame_records(expected_groups)
    assert any(row["low_sample"] for row in actual_groups)

    actual_variants = api_results.variants(ROOT, "poverty_gap")
    expected_variants = dashboard_data.variant_table(variants, "poverty_gap")
    assert actual_variants["table"] == api_results.frame_records(expected_variants, index_name="scenario_id")
    assert actual_variants["best_scenario"] == dashboard_data.best_scenario_per_variant(variants, "poverty_gap")
