# Runs finaux

Fichier généré par `tools/write_final_runs_manifest.py` : les valeurs viennent des `run_metadata*.json`.

- Mode : `report` · reportable : `True` · commit du dépôt : `8a9c271`
- Budget annuel commun : 2,743,778,411.86 MAD (weighted_national_MAD_per_year)
- Part du transfert consommée : 0.75
- Graine de base : 21 · mois : 12 · scénarios : S0, S1, S2, S3
- Chocs : probabilité 0.1, taille 0.05 à 0.2 de la consommation de base
- S2 : `size_proportional` · S3 : `gap_closure` (multiple 1.0 dans le run principal)

| Run | Fichier de résultats | Réplications | Lignes | Population (SHA-256, début) | Paramètre modifié | SHA-256 du fichier |
|---|---|---|---|---|---|---|
| run principal | `simulation_results.csv` | 10 | 7,665,600 | `7433a42e6fa1` | — | `1b29af213d63ae55eac5172e3dc71191de8ce998487dfb774d6131a746c54ec7` |
| sensibilité `budget_025` | `simulation_results_budget_025.csv` | 3 | 2,299,680 | `7433a42e6fa1` | annual_budget_mad = 1371889205.9324665 | `27695f5cdd14f32ddeab0317879e6973a4416b5e2c048348aee313a2c4d3dfbe` |
| sensibilité `budget_1pct` | `simulation_results_budget_1pct.csv` | 3 | 2,299,680 | `7433a42e6fa1` | annual_budget_mad = 5487556823.729866 | `e485e1bf037f3ccb674507e85776f640dfb7113120ebb870fc82e18aa6a68ea0` |
| rejeu `calage_taille` | `simulation_results_calage_taille.csv` | 3 | 2,299,680 | `74188041e605` | — | `7837aed5e162e6d282edb8493c14e71f5f2dd39ae0b544527a8cad2033b7674c` |
| rejeu `dam_sans_g9` | `simulation_results_dam_sans_g9.csv` | 3 | 2,299,680 | `7a94f8f32ef7` | — | `69802b171c9f1cdafdef3551cf3fb1c6c838d3be8c1e67db018f134752ede880` |
| rejeu `pauvre_seul` | `simulation_results_pauvre_seul.csv` | 3 | 2,299,680 | `e5f9ed918be4` | — | `e0733850da4ff0d1d0dcb578fe0f0bc3fc66b3f07b07a30c8bfde2228d0b0b76` |
| sensibilité `s3_grossup` | `simulation_results_s3_grossup.csv` | 3 | 2,299,680 | `7433a42e6fa1` | s3_gap_multiple = 1.3333333333333333 | `d829841c5980be2ec8f40eb317ac3c960ccf66306c07e20846e1b42522e6c269` |
| sensibilité `share_1_0` | `simulation_results_share_1_0.csv` | 3 | 2,299,680 | `7433a42e6fa1` | transfer_consumption_share = 1.0 | `7636ca8697d841588860c65c48cba7675c7e2fc891afd3a189fab1ce00b2eba3` |

Les sensibilités ne changent qu'un paramètre (colonne « Paramètre modifié ») ; `s3_grossup` a été choisie après avoir constaté que S3 ne modifie pas le taux de pauvreté : sensibilité a posteriori, pas un remplacement de D10.
