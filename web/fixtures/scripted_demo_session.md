# Session d'orchestration · run run_0005 · 2026-12-08T11:27:27Z

> ⚠ MODÈLE SCRIPTÉ : aucun LLM n'est appelé. Les choix ci-dessous sont rejoués, pas décidés par un modèle ; la démo montre le câblage (agents, serveurs MCP, garde-fous, messages), pas la qualité des choix de Gemini.

Modèles : supervisor = scripté (aucun LLM), generateur = scripté (aucun LLM), simulateur = scripté (aucun LLM), analyste = scripté (aucun LLM), redacteur = scripté (aucun LLM)

## Décisions du superviseur

1. choix refusé : 'analyste'. Autorisés : ['generateur']
2. generateur : Avant tout, il faut s'assurer que la population est fiable.
3. simulateur : La population est vérifiée : je contrôle le run de simulation à analyser.
4. analyste : Le run est validé et reportable : on peut calculer les indicateurs.
5. redacteur : L'analyse est terminée : on peut rédiger le rapport.
6. FINISH : Le rapport est rédigé et chaque agent a terminé.

## Travail des agents

## generateur
  → appelle pop_list_raw_files()
  ← pop_list_raw_files : ✓ ok
  → appelle pop_inspect_data()
  ← pop_inspect_data : ✓ ok
  → appelle pop_compare_rgph()
  ← pop_compare_rgph : • error=Fichier introuvable : None. Voir data/raw/README.md.
  → appelle pop_build_population(confirmed=false)
  ← pop_build_population : ✓ aperçu validé en mémoire, identique au fichier existant : True (rien écrit)
  ✎ Données brutes présentes et inspectées ; le RGPH est absent du dépôt (comparaison impossible) ; la reconstruction de la population est identique au fichier existant.
## simulateur
  → appelle sim_validate_output(label=run_0005)
  ← sim_validate_output : ✓ validation du run : True
  ✎ Le run est enregistré, validé et reportable.
## analyste
  → appelle ana_check_population()
  ← ana_check_population : ✓ ok
  → appelle ana_check_simulation()
  ← ana_check_simulation : ✓ ok
  → appelle ana_read_run_metadata()
  ← ana_read_run_metadata : ✓ ok
  → appelle ana_compute_metrics()
  ← ana_compute_metrics : ✓ indicateurs de 4 scénarios, base personne : coef_indiv
  ✎ Population et simulation vérifiées, métadonnées cohérentes, indicateurs calculés.
## redacteur
  → appelle sim_get_budget_account(label=run_0005, scenario_id=S3, run_id=R1)
  ← sim_get_budget_account : ✓ compte budgétaire S3 (réplication R1) lu : utilisation du budget 0.4882
  ✎ Rapport sur le run run_0005. Pauvreté (base personne : {{analysis.run_0005.person_basis}}) : S0 {{impact.run_0005.S0.poverty_headcount:pct2}}, S1 {{impact.run_0005.S1.poverty_headcount:pct2}}, S2 {{i…

## Messages entre agents (D18)

| agent | statut | run | population | reportable | note |
|---|---|---|---|---|---|
| generateur | ok | None | base | None | 15970 ménages, 499 Pauvre, 1998 éligibles : reconstruction identique à population.csv |
| simulateur | ok | run_0005 | base | True | run validé et reportable, joué sur la population vérifiée par le Générateur |
| analyste | ok | run_0005 | base | True | base personne : coef_indiv |
| redacteur | ok | run_0005 | base | True | rapport rédigé, chiffres insérés par le code |

## Statut final : complete

## Rapport

Rapport sur le run run_0005. Pauvreté (base personne : coef_indiv) : S0 5.03%, S1 3.65%, S2 3.53%, S3 5.03%. Écart de pauvreté : S0 0.0099, S3 0.0029. S3 utilise 48.8% du budget. Résultats conditionnels aux hypothèses, sans causalité ni prévision.
