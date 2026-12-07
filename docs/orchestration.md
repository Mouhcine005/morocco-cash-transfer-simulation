# Orchestration multi-agents

Ce document décrit le graphe commun (`src/orchestration/`) qui relie les agents des deux personnes. Les calculs ne
sont jamais faits par un modèle : les agents choisissent des outils et lisent leurs résultats.

## Vue d'ensemble

```mermaid
flowchart LR
    SUP["Superviseur<br/>(Gemini, outil Route)"] -->|simulateur| SIM["Simulateur<br/>outils sim_* (FastMCP)"]
    SUP -->|analyste| ANA["Analyste<br/>outils ana_* de la Personne 1 (FastMCP)"]
    SUP -->|redacteur| RED["Rédacteur<br/>chiffres insérés par le code"]
    SIM -->|message D18| SUP
    ANA -->|message D18| SUP
    RED -->|message D18| SUP
    SUP --> FIN["FINISH"]
```

Deux processus MCP indépendants sont lancés, chacun avec son dossier de travail (les deux projets ont un paquet `src`,
ils ne partagent donc jamais un interpréteur) :

| Serveur | Préfixe | Dossier | Outils |
|---|---|---|---|
| Simulation (Personne 2) | `sim_` | racine du dépôt | `sim_run_scenario`, `sim_list_runs`, `sim_get_budget_account`, `sim_validate_output` |
| Analyse (Personne 1) | `ana_` | `analyse_population/` | `ana_check_population`, `ana_check_simulation`, `ana_read_run_metadata`, `ana_compute_metrics`, `ana_publish_metrics`, `ana_read_decisions` |

## Qui décide quoi

- **Le modèle (Gemini) décide** : quel agent travaille ensuite (superviseur), quels outils appeler et dans quel ordre
  (chaque agent), la rédaction du texte du rapport.
- **Le code garantit** (garde-fous, indépendants du modèle) :
  - `allowed_next` : un agent n'est choisissable que si sa condition est remplie (l'Analyste après un run validé et
    reportable, le Rédacteur après une analyse réussie, FINISH après le rapport ou si rien n'est possible), au plus deux
    fois chacun, limite de décisions ;
  - un choix interdit est renvoyé au modèle avec la liste des agents autorisés (boucle de rétroaction) ; trois refus
    arrêtent la session ;
  - les arguments de données des outils d'analyse (fichiers, population, budget, base de poids) sont fixés par le code :
    le modèle ne peut pas pointer un outil vers un autre fichier ni inventer un budget ;
  - l'Analyste ne peut pas conclure avant que `ana_check_simulation`, `ana_read_run_metadata` et `ana_compute_metrics`
    aient réussi (boucle de rétroaction, deux relances) ;
  - le Rédacteur écrit avec des marqueurs `{{clé:format}}` ; le code insère les valeurs et refuse tout nombre écrit à la
    main ou toute clé inconnue (deux relances) ; un run non reportable ajoute un bandeau « développement ».

## Messages entre agents (D18)

Chaque agent laisse un message JSON construit par le code à partir des sorties d'outils :
`from`, `status` (`ok`, `failed`, `refused`), `run_label`, `results_path`, `metadata_path`, `population_variant`,
`population_sha256`, `reportable`, `note`, `at`.

## Mémoire

Les messages sont ajoutés à `outputs/orchestration/memory.jsonl` ; le superviseur lit les derniers au démarrage d'une
session. Cette mémoire est un contexte : l'état de la session courante et la liste des agents autorisés priment.
Le registre des runs (`outputs/runs/registry.jsonl`) est la mémoire du Simulateur et du Rédacteur.

## Préparation des fichiers et validation humaine

- Les outils de la Personne 1 ne lisent que dans leur propre dossier : le code copie les fichiers du run dans
  `analyse_population/outputs/orchestration/<run>/` et vérifie que la population qu'il y trouve est exactement celle du
  run (SHA-256 de `run_metadata`). Une population différente est refusée avant toute analyse.
- L'outil sensible `ana_publish_metrics` demande une validation humaine : le terminal pose la question ; seulement après
  un « oui » le code lance la commande d'approbation de la Personne 1 (`python -m src.agents.confirm approve <id>`) puis
  rappelle l'outil avec le jeton. Le modèle ne voit ni ne crée aucun jeton.
- La clé du modèle n'est jamais transmise aux processus MCP.

## Un modèle par agent

`GEMINI_MODEL` fixe le modèle par défaut ; `GEMINI_MODEL_SUPERVISOR`, `GEMINI_MODEL_SIMULATEUR`,
`GEMINI_MODEL_ANALYSTE` et `GEMINI_MODEL_REDACTEUR` permettent d'en choisir un par agent (quotas journaliers séparés).

## Ce qui est testé, et comment

- Tests unitaires (`tests/orchestration/`) : graphe, garde-fous, boucle de refus, mémoire, validation humaine et flux de
  jeton avec de faux outils, préparation des fichiers, arguments fixés. Un modèle scripté remplace Gemini : cela teste
  le graphe, pas la qualité des choix de Gemini.
- Test de bout en bout (`tests/orchestration/test_e2e_mcp.py`, `ORCH_E2E=1`) : vrais serveurs MCP des deux personnes,
  vraie commande d'approbation, modèle scripté.
- Un lancement réel avec Gemini (`python -m src.orchestration.run`) est la seule partie qui dépend du fournisseur
  (quotas, latence) ; ses traces sont dans `outputs/orchestration/`.
