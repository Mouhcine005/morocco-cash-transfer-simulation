# Résultats de la partie analyse (Personne 1)

Indicateurs calculés par `src/analysis/export.py` sur les runs de simulation de la Personne 2 (mode `report`, paramètres approuvés). **Résultats conditionnels aux données et aux hypothèses de simulation : ce ne sont ni des estimations causales ni des prévisions.**

## Cas de base (10 réplications)
| Fichier | Contenu |
|---|---|
| `scenario_metrics.csv` | Indicateurs par réplication et par scénario (S0 à S3) : pauvreté, écart de pauvreté, Gini, coût, utilisation du budget, ciblage. Une base ménage et une base personne quand les deux existent. |
| `group_impacts.csv` | Impacts par sous-groupe (milieu, région, taille du ménage, enfants, éligibilité). Les groupes de moins de 500 ménages non pondérés sont signalés « effectif faible ». |
| `metric_definitions.csv` | Définition de chaque indicateur. |
| `analysis_metadata.json` | Traçabilité : sha256 de la population, de la simulation et des poids personne, budget, réplications. |
| `run_metadata_principal.json` | `run_metadata.json` du run principal de la Personne 2 (graines, paramètres, comptes budgétaires). |

Budget annuel commun : 2 743 778 411,864933 MAD (`budget_basis = weighted`).

## Variantes de sensibilité (3 réplications chacune)
`variantes/metrics_<variante>/` contient les mêmes fichiers pour `pauvre_seul`, `dam_sans_g9` et `calage_taille`. `comparison_variants.csv` les compare au cas de base (moyenne sur les réplications). Les variantes n'ont que 3 réplications contre 10 : de petits écarts peuvent venir de ce nombre et pas de la variante.

## Reproduire
```
python -m src.analysis.export --simulation outputs/final/simulation_results.csv --budget 2743778411.864933
python -m tools.compare_variants
```
Le fichier `simulation_results.csv` (environ 490 Mo) n'est pas dans le dépôt : il est produit par le simulateur de la Personne 2 (graine de base 21).
