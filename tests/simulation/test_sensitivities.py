from dataclasses import replace
from pathlib import Path

import pytest

from src.simulation import sensitivities as sens
from src.simulation.consumption import load_consumption_config
from src.simulation.population_loader import load_population
from src.simulation.runner import run_experiment
from src.simulation.scenarios import load_scenario_config
from src.simulation.shocks import load_shock_config


@pytest.fixture
def approved():
    scn = replace(load_scenario_config("configs/scenarios.yaml"), status="approved", annual_budget_mad=1000.0)
    con = replace(load_consumption_config("configs/consumption.yaml"), status="approved", transfer_consumption_share=0.75)
    return scn, con


def test_each_sensitivity_changes_exactly_one_parameter(approved):
    scn, con = approved
    s, c, info = sens.build("budget_025", scn, con)
    assert s.annual_budget_mad == 500.0 and c == con and list(info["changed"]) == ["annual_budget_mad"]
    s, c, info = sens.build("budget_1pct", scn, con)
    assert s.annual_budget_mad == 2000.0
    s, c, info = sens.build("share_1_0", scn, con)
    assert c.transfer_consumption_share == 1.0 and s == scn
    s, c, info = sens.build("s3_grossup", scn, con)
    assert s.s3_gap_multiple == pytest.approx(1 / 0.75) and info["chosen_after_seeing_results"] is True
    assert sens.build("budget_025", scn, con)[2]["chosen_after_seeing_results"] is False


def test_unknown_name_and_unapproved_base_are_refused(approved):
    scn, con = approved
    with pytest.raises(ValueError, match="unknown"):
        sens.build("nope", scn, con)
    with pytest.raises(ValueError, match="approve"):
        sens.build("share_1_0", replace(scn, annual_budget_mad=None), con)


def test_tagged_run_writes_tagged_files_and_records_the_change(approved, tmp_path):
    scn, con = approved
    shk = replace(load_shock_config("configs/shocks.yaml"), status="approved")
    pop = load_population("data/mock/population_mock.csv")
    s, c, info = sens.build("s3_grossup", scn, con)
    res = run_experiment(pop, s, shk, c, n_replications=1, base_seed=3, mode="report", target="eligible",
                         out_dir=tmp_path, population_path="data/mock/population_mock.csv",
                         extra_metadata={"sensitivity": info}, run_tag="s3_grossup")
    assert Path(res.results_path).name == "simulation_results_s3_grossup.csv"
    assert Path(res.metadata_path).name == "run_metadata_s3_grossup.json"
    assert res.metadata["extra"]["sensitivity"]["changed"]["s3_gap_multiple"] == pytest.approx(1 / 0.75)
