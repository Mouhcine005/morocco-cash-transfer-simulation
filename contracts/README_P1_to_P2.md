# Livrables de Personne 1 pour Personne 2

Dépôt : https://github.com/mohamed-kar1/morocco-cash-transfer-simulation (voir `SOURCE.md` pour la version).

| Fichier | Contenu |
|---|---|
| `contracts/data_dictionary.md` | Schéma de `population.csv`, convention de `simulation_results.csv` (D15), sorties de la partie B |
| `contracts/pending_decisions.md` | Registre des décisions D1 à D17, avec les réponses à tes questions |
| `contracts/methodology.md` | Sources, méthode, indicateurs, limites |
| `contracts/data_sources.md` | Sources et dates d'accès, dont la page du HCP pour les seuils de pauvreté (Q4) |
| `data/processed/population.csv` | Vraie population : 15 970 ménages, 10 colonnes |
| `data/mock/population_mock.csv` | Population fictive de 20 ménages |
| `data/mock/simulation_results_mock.csv` | Exemple du format attendu en sortie (valeurs fictives) |
| `REPONSES_P1.md` | Réponses à Q1 à Q6 |
| `SOURCE.md` | Référence du dépôt et contrôles du fichier de population |
| `tools/` | Validateur de P1 : à lancer sur ta sortie avant de me l'envoyer |

## Contrôler ta sortie

```
pip install pandas
python tools/check_output.py MON_FICHIER.csv data/processed/population.csv
```
Le contrôle est celui que P1 applique avant tout calcul : 12 colonnes dans l'ordre, clé unique, 12 mois par ménage, S0 sans transfert, `consumption_outcome` >= 0, formules de `disposable_resources` et `equiv_consumption_outcome`, poids et éligibilité identiques à la population.

## Ce qui reste à décider (ton périmètre)

D9 (budget, calendrier, dépassement), D10 (formules S1 à S3), D11 (chocs, réponse de consommation), D13 (réplications). Le budget doit être appliqué au coût pondéré par `household_weight` (D15).
