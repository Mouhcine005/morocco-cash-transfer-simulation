# Morocco Cash-Transfer Policy Evaluation Simulation: Person 2 repo

Behavior Simulator (S0-S3, 12 monthly steps, common budget) and
Report Writer / Streamlit Dashboard.

**Simulation outputs are conditional on data and assumptions. They are not
causal estimates or forecasts of a real programme.**

## Ownership
- Person 2 (this repo): `src/simulation/`, `src/reporting/`, `app/`
- Person 1 (separate repo): Population Generator and Distributional Impact Analyst

## Shared contracts
`contracts/` holds read-only copies of Person 1's schemas and mock fixtures.
`contracts/SOURCE.md` records the source repo and commit they came from.
Schemas are frozen: do not edit them here. Propose changes to Person 1 first.

## Status
Work in progress. Open decisions (budget, S2/S3 formulas, shocks, consumption
response) are tracked in `docs/model_assumptions.md` (to be created).

<!-- data-section -->
## Données

Enquête Nationale sur la Consommation et les Dépenses des Ménages (ENCDM) 2014, microdonnées anonymisées du
Haut-Commissariat au Plan (HCP), utilisées et redistribuées dans les conditions d'utilisation de la documentation
fournie avec les données. Les fichiers dérivés (`population.csv`, variantes de sensibilité, `person_weights.csv`) sont
construits par `analyse_population/src/population/` à partir de ces microdonnées.

Les fichiers de données sont versionnés **octet pour octet** (`.gitattributes`) : les empreintes SHA-256 de
`analyse_population/data/SHA256SUMS.txt` doivent correspondre à celles de vos copies, et le `sha256` de la population
enregistré dans chaque `run_metadata*.json` est celui de ces fichiers.
