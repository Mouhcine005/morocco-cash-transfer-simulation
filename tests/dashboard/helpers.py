"""Small synthetic copy of Person 1's export format, for the dashboard tests."""
import json
from pathlib import Path

import pandas as pd

# poverty headcount / gap / gini per scenario (same for the two replications except R2 = +0.001)
VALUES = {"poverty_headcount": {"S0": 0.050, "S1": 0.036, "S2": 0.035, "S3": 0.050},
          "poverty_gap": {"S0": 0.0100, "S1": 0.0068, "S2": 0.0064, "S3": 0.0030},
          "gini": {"S0": 0.395, "S1": 0.391, "S2": 0.391, "S3": 0.393},
          "mean_equiv_consumption": {"S0": 1500.0, "S1": 1510.0, "S2": 1511.0, "S3": 1503.0}}


def make_exports(folder: Path, mode: str = "réel", with_groups=True, with_variants=True,
                 variants_dir: str = "sensitivity") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for run, bump in (("R1", 0.0), ("R2", 0.001)):
        for sc in ("S0", "S1", "S2", "S3"):
            for metric, by in VALUES.items():
                for basis in ("personne", "ménage"):
                    rows.append(dict(run_id=run, scenario_id=sc, metric=metric, value=by[sc] + bump * (metric != "mean_equiv_consumption"),
                                     weighting_basis=basis, time_basis="x", denominator=1.0, notes=""))
            rows.append(dict(run_id=run, scenario_id=sc, metric="budget_utilization", value=0.488 if sc == "S3" else 1.0,
                             weighting_basis="ménage (poids ménage x taille)", time_basis="x", denominator=1.0, notes=""))
    pd.DataFrame(rows).to_csv(folder / "scenario_metrics.csv", index=False)
    if with_groups:
        g = []
        for run in ("R1", "R2"):
            for sc in ("S0", "S3"):
                for val, low in (("urbain", False), ("rural", False), ("Dakhla", True)):
                    g.append(dict(run_id=run, scenario_id=sc, subgroup_dimension="urban_rural" if val != "Dakhla" else "region",
                                  subgroup_value=val, metric="poverty_headcount", value=0.05 if sc == "S0" else 0.04,
                                  weighting_basis="personne", denominator=1.0,
                                  notes="effectif faible : 305 ménages non pondérés (< 500)" if low else ""))
        pd.DataFrame(g).to_csv(folder / "group_impacts.csv", index=False)
    if with_variants:
        (folder / variants_dir).mkdir(exist_ok=True)
        pd.DataFrame([
            dict(scenario_id="S0", metric="poverty_gap", base=0.0100, pauvre_seul=0.0100, ecart_pauvre_seul=0.0),
            dict(scenario_id="S1", metric="poverty_gap", base=0.0068, pauvre_seul=0.0022, ecart_pauvre_seul=-0.0046),
            dict(scenario_id="S3", metric="poverty_gap", base=0.0030, pauvre_seul=0.0029, ecart_pauvre_seul=-0.0001),
        ]).to_csv(folder / variants_dir / "comparison_variants.csv", index=False)
    (folder / "analysis_metadata.json").write_text(json.dumps({
        "generated_at": "2026-12-06T13:38:00+00:00", "mode": mode, "runs": ["R1", "R2"], "scenarios": ["S0", "S1", "S2", "S3"],
        "person_basis": "coef_indiv", "inputs": {"population": {"sha256": "ab" * 32}, "simulation_results": {"sha256": "cd" * 32}},
        "input_rows": {"population": 15970, "simulation_results": 1}}), encoding="utf-8")
    return folder
