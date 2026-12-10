# Évaluation d'impact de transferts monétaires par simulation multi-agents

Projet 49 · Maroc · ENCDM 2014 · Master 2 AI Systems Engineering, « Intelligence Artificielle Agentique »
(Pr. Yman Chemlal, FSBM, Casablanca) · Personne 1 : Mohamed Amine Karany · Personne 2 : Ayar Mouhcine

On compare quatre règles d'allocation d'un même budget de transferts monétaires sur une population synthétique de
15 970 ménages marocains, sur 12 mois, avec des chocs mensuels : **S0** aucun transfert, **S1** même somme, **S2**
proportionnelle à la taille du ménage, **S3** ciblage des ménages pauvres.

> **Les résultats sont conditionnels aux données et aux hypothèses. Ce ne sont ni des estimations causales ni des
> prévisions d'un programme réel.** Budget, chocs et part du transfert consommée sont des hypothèses de travail.

## Les quatre agents du catalogue

| Agent | Où | Rôle |
|---|---|---|
| Générateur-Population | `analyse_population/src/population/`, agent dans `analyse_population/src/agents/` | construit `population.csv` depuis l'ENCDM 2014, variantes de sensibilité |
| Simulateur-Comportements | `src/simulation/` (Mesa), agent `src/agents/simulateur.py`, outils MCP `src/agent_tools/` | simule S0 à S3 avec mêmes chocs, réplications, budget commun |
| Analyste-Impact-Distributionnel | `analyse_population/src/analysis/`, agent `src/orchestration/analyste.py` | pauvreté, écart, Gini, ciblage, sous-groupes |
| Rédacteur | `src/agents/redacteur.py`, `src/agents/grounding.py` | rapport dont **chaque chiffre est inséré par le code** |

Un superviseur (Gemini) choisit l'agent suivant ; le code n'autorise que les choix possibles. Le détail (garde-fous,
messages entre agents, mémoire, validation humaine des écritures) est dans [`docs/orchestration.md`](docs/orchestration.md).
La chaîne complète est Générateur → Simulateur → Analyste → Rédacteur : le Générateur est relié (aperçu seulement, aucune
écriture) quand `pyreadstat` et les microdonnées brutes sont disponibles ; sinon la chaîne tourne sans lui.
Pour la voir fonctionner de bout en bout : `python -m src.orchestration.run --scripted-demo` (aucun LLM, câblage
seulement) ou `python -m src.orchestration.run` (Gemini) ; le déroulé s'affiche en direct et un journal est écrit.

Pile : Python, Mesa, LangGraph, FastMCP, Gemini. Tableau de bord : Streamlit.

## Premiers résultats (run principal, base personne, moyenne de 10 réplications)

| | S0 | S1 | S2 | S3 |
|---|---|---|---|---|
| Taux de pauvreté | 5,03 % | 3,65 % | 3,53 % | 5,03 % |
| Écart de pauvreté | 0,00989 | 0,00681 | 0,00641 | 0,00286 |
| Part du budget utilisée | – | 100 % | 100 % | 48,8 % |

Source : `analyse_population/resultats/scenario_metrics.csv` (à relire dans le tableau de bord). S3 ne modifie pas le
taux de pauvreté mais réduit sa profondeur : le transfert qui comble l'écart n'est consommé qu'à 75 % (hypothèse D11).
Sur la variante « pauvre seul », S1 et S2 réduisent davantage l'écart que S3 : « S3 réduit le plus l'écart » n'est pas
robuste au ciblage. Sensibilités sur le budget, la part consommée et S3 majoré : `tools/run_sensitivities.py`.

## Installation (Windows, PowerShell)

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -r requirements-agents.txt
pip install -r requirements-viz.txt            # visualiseur Mesa (Solara)
pip install -r analyse_population/requirements.txt   # tests et outils de la Personne 1 (pyreadstat)
copy .env.example .env                           # puis renseigner GEMINI_API_KEY et GEMINI_MODEL (jamais commités)
```

The web app includes read-only fixtures under `web/fixtures/` for the recorded scripted session, report, and memory hand-offs. They are used when local orchestration outputs are absent. The session transcript is from an older Markdown-only run, so it is shown as a transcript rather than a structured replay.

## Interface web

L'interface locale présente les résultats publiés, leur provenance, les documents du projet et les sessions d'orchestration. Elle démarre en français; le sélecteur permet de passer en anglais. L'API écoute uniquement sur `127.0.0.1` et n'expose jamais la clé Gemini.

```powershell
# Une fois les dépendances Python du projet installées
pip install -r requirements-web.txt
cd web
npm install
npm run build
cd ..
python tools/serve_web.py
```

Ouvrir `http://127.0.0.1:8000`. Pour le développement avec rechargement Vite :

```powershell
python tools/serve_web.py --dev
```

La page Pipeline lance d'abord une démo scriptée; le mode live demande une confirmation explicite et utilise le quota Gemini. L'option de publication ouvre une demande d'approbation avant toute écriture. Contrôles web :

```powershell
cd web
npm run typecheck
npm run lint
npm test
npm run build
cd ..
python -m pytest tests/web tests/orchestration/test_events.py -q
```

`.env` : `GEMINI_MODEL` (défaut) et, en option, `GEMINI_MODEL_SUPERVISOR`, `GEMINI_MODEL_SIMULATEUR`,
`GEMINI_MODEL_ANALYSTE`, `GEMINI_MODEL_REDACTEUR` (quotas séparés).

## Reproduire

```powershell
python -m pytest -q                              # tests de la Personne 2 et de l'orchestration
cd analyse_population ; python -m pytest -q ; cd ..   # tests de la Personne 1

# Runs finaux (mode report : paramètres lus dans configs/*.yaml, tous approuvés ; population versionnée)
python tools/run_experiment.py --mode report --replications 10 --base-seed 21 --out-dir outputs/final
python tools/run_experiment.py --mode report --replications 3 --base-seed 21 --variant pauvre_seul --population analyse_population/data/processed/sensitivity/population_pauvre_seul.csv --out-dir outputs/final
python tools/run_sensitivities.py                # budget x0,5 et x2, part consommée 1,0, S3 majoré (3 réplications)
python tools/register_final_runs.py              # enregistre les runs finaux dans le registre des agents
python tools/write_final_runs_manifest.py        # docs/final_runs.md : fichiers, paramètres, SHA-256

# Indicateurs (Personne 1), tableau de bord, graphe multi-agents
cd analyse_population ; python -m src.analysis.export --simulation <simulation_results.csv> --budget <MONTANT> ; cd ..
streamlit run src/dashboard/app.py
python -m src.orchestration.run --scripted-demo   # sans LLM : tout le câblage, en direct
python -m src.orchestration.run                   # avec Gemini : le modèle choisit l'agent suivant
solara run src/visualization/app.py              # visualiseur Mesa (développement)
```

Rejeux `dam_sans_g9` et `calage_taille` : même commande que `pauvre_seul` avec leur fichier de
`analyse_population/data/processed/sensitivity/`. Le validateur de la Personne 1 est dans `tools/p1/` et vérifie chaque
fichier de résultats face à la population utilisée.

## Structure

```
analyse_population/   projet de la Personne 1 (population, analyse, ses agents, résultats dans resultats/, ses tests)
src/simulation/       modèle Mesa, budget, chocs, consommation, scénarios, runner, sensibilités
src/agent_tools/      serveur MCP de simulation (outils sim_*)
src/agents/           Simulateur, Rédacteur, ancrage des chiffres, adaptateur Gemini
src/orchestration/    graphe commun : superviseur, Analyste, mémoire, préparation des fichiers
src/dashboard/        tableau de bord Streamlit (lit les exports de la Personne 1)
src/visualization/    visualiseur Mesa
configs/              paramètres approuvés (budget, S2/S3, chocs, part consommée)
docs/                 registre des décisions (model_assumptions.md), orchestration, runs finaux
contracts/            schémas partagés entre les deux personnes (figés)
tools/                lanceurs, vérifications, préparation des données
tests/                tests de la Personne 2
```

## Paramètres approuvés

Budget annuel commun 2 743 778 411,86 MAD (0,5 % de la consommation annuelle pondérée), versé en 12 mensualités
égales, réduit proportionnellement en cas de dépassement ; S2 proportionnelle à la taille ; S3 comble l'écart de
pauvreté (le budget non dépensé est enregistré) ; chocs mensuels de probabilité 0,10, taille uniforme de 5 % à 20 % de la
consommation de base, identiques dans S0 à S3 ; part du transfert consommée 0,75 ; 10 réplications (3 par rejeu),
graine de base 21. Décisions et dates : `docs/model_assumptions.md`.

<!-- data-section -->
## Données

Enquête Nationale sur la Consommation et les Dépenses des Ménages (ENCDM) 2014, microdonnées anonymisées du
Haut-Commissariat au Plan (HCP), utilisées et redistribuées dans les conditions d'utilisation de la documentation
fournie avec les données. Les fichiers dérivés (`population.csv`, variantes de sensibilité, `person_weights.csv`) sont
construits par `analyse_population/src/population/` à partir de ces microdonnées.

Les fichiers de données sont versionnés **octet pour octet** (`.gitattributes`) : les empreintes SHA-256 de
`analyse_population/data/SHA256SUMS.txt` doivent correspondre à celles de vos copies, et le `sha256` de la population
enregistré dans chaque `run_metadata*.json` est celui de ces fichiers.

## Limites

- Résultats conditionnels : les hypothèses de budget, de chocs et de consommation sont arbitraires, pas estimées.
- Les écarts de taille de ménage avec le RGPH 2014 (3,32 points) ne sont pas entièrement expliqués ; la variante
  « calage sur la taille » en mesure l'effet.
- S3 ne dépense qu'une part du budget par construction ; comparer aussi par MAD dépensé.
- Le lancement réel du graphe avec Gemini dépend des quotas et de la latence du fournisseur.
