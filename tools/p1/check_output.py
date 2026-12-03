"""Contrôle d'un simulation_results.csv face à population.csv, avant de l'envoyer à P1.

Usage (depuis la racine du zip) :
    python tools/check_output.py data/mock/simulation_results_mock.csv data/mock/population_mock.csv
    python tools/check_output.py MON_FICHIER.csv data/processed/population.csv

Affiche « OK » si la convention D15 est respectée, sinon la liste des problèmes. Nécessite pandas.
"""
import sys

import pandas as pd

from validate_simulation_results import validate_simulation_results


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    sim = pd.read_csv(sys.argv[1], dtype={"household_id": str, "run_id": str, "scenario_id": str})
    pop = pd.read_csv(sys.argv[2], dtype={"household_id": str})
    try:
        validate_simulation_results(sim, pop)
    except ValueError as err:
        raise SystemExit(str(err))
    print(f"OK : {len(sim)} lignes, {sim['run_id'].nunique()} réplication(s), scénarios {sorted(sim['scenario_id'].unique())}")


if __name__ == "__main__":
    main()
