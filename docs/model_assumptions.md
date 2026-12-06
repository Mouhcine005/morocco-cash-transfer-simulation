# Model assumptions and pending-decisions register (Person 2)

Owner: Person 2 (Behavior Simulator, Report/Dashboard). Created: 2026-11-29.
Contract snapshot used: Person 1 repo, commit `34b1e5b0a363c64f424e157b1502359e7596586a` (see `contracts/SOURCE.md`).

This file separates what is **documented**, what Person 1 has **decided**, what is **pending**, and what is only a
**development placeholder**. Simulation outputs are conditional on these choices; they are not causal estimates or forecasts.

## 1. Evidence labels

| Label | Meaning |
|---|---|
| `[DOC]` | Stated in the Master Project Document or the Person 2 Guide. |
| `[P1]` | Decided by Person 1 in `contracts/pending_decisions.md` or `contracts/data_dictionary.md`. Revisable at schema alignment (M2). Not independently verified by Person 2 unless stated. |
| `[PENDING]` | No value exists yet. Needs evidence or team approval. Must not be filled in silently. |
| `[DEV]` | Placeholder used only so code can run on mock data. Never reported as a result or calibration. |
| `[OPEN-Q]` | Question raised by Person 2 for Person 1 / the team. |

## 2. Inputs we can rely on (from Person 1, commit 34b1e5b)

| Item | Value / rule | Label |
|---|---|---|
| Population source | ENCDM 2014 only (HCP), no IPF, survey weights kept | `[P1]` D1 |
| `household_weight` | `coef_menage` (households represented). Person-level weight `coef_indiv` is an internal P1 file, not in the contract | `[P1]` D7, D14 |
| `baseline_consumption` | `DAM / 12`, MAD per month, current 2014 prices | `[P1]` D3, D4 |
| `equivalence_factor` | household size | `[P1]` D2 |
| `equiv_consumption` | `baseline_consumption / equivalence_factor`, MAD per person per month | `[P1]` D2 |
| Poverty line | 4,667 MAD (urban) and 4,312 MAD (rural) per person per year, 2014 MAD; monthly = divide by 12. P1 says it checked the HCP page on 2026-11-23. | `[P1]` D5 (not yet verified by P2) |
| Eligibility | `eligible_baseline = 1` if HCP "Pauvre" or "Vulnerable"; fixed for all 12 months | `[P1]` D6 |
| Children | `children_count` = persons under 15 | `[P1]` D8 |
| Real population size | 15,970 households; weights sum to 7,190,456; 499 Pauvre; 1,998 eligible | `[P1]` (real file is not in this repo) |
| `poverty_line` column | Not in `population.csv`; compute from `urban_rural` | `[P1]` D14 |
| `household_id` type | Integer in the real file, string (`H001`) in the mock. Code must accept both | observed in contracts |

## 3. Output convention required by Person 1's analysis (D15, D16, D17)

These are Person 1's requirements for consuming `simulation_results.csv`. They are provisional until aligned with Person 2.

- Grain: one row per household x month x scenario x replication. Unique key: `run_id, scenario_id, month, household_id`. `[P1]`
- Months are numbered 1 to 12. `[P1]`
- Amounts (`economic_shock`, `transfer_amount`, `disposable_resources`, `consumption_outcome`) are MAD per month. `[P1]`
- `economic_shock` is zero or negative in the mock and described as "negative or zero". `[P1]` -> see Q1
- `disposable_resources = baseline_consumption + economic_shock + transfer_amount`. `[P1]`
- `equiv_consumption_outcome = consumption_outcome / equivalence_factor` (MAD per person per month). `[P1]`
- Same shocks in S0-S3 within a replication. `[DOC]` and `[P1]`
- Budget must be enforced on the **weighted** cost (`household_weight` x transfers), not the raw sample sum. `[P1]`
- Transfers are rounded to the cent; the budget check tolerates up to half a cent per monthly transfer. `[P1]`
- A "recipient" is a household with `transfer_amount > 0` in at least one month. `[P1]` D16
- Welfare per scenario is the mean of the 12 monthly equivalised consumption values, compared with the monthly line; costs are cumulated over 12 months. `[P1]` D17

## 4. Pending decisions owned by Person 2 (no values yet)

| ID (P1 register) | Decision | Status |
|---|---|---|
| D9 | Common annual budget amount (in MAD, national weighted basis) | `[APPROVED 2026-12-06]` 2,743,778,411.86 MAD per year (0.5% of weighted annual consumption of the base population), the same absolute amount for every run and variant. Sensitivities: 0.25% and 1% (planned) |
| D9 | Payment schedule (monthly installments, other) | `[APPROVED 2026-12-06]` 12 equal monthly installments |
| D9 | Overrun rule (proportional scaling or prioritisation) | `[APPROVED 2026-12-06]` proportional scaling |
| D10 | S1 equal transfer: how the amount is derived from the budget | `[APPROVED 2026-12-06]` budget split equally among eligible households (allocation_mode budget_split) |
| D10 | S2 household-size formula, minimum, maximum | `[APPROVED 2026-12-06]` proportional to household size, no minimum or maximum (the under-18 children variant is a sub-group only, no replay) |
| D10 | S3 poverty-gap formula, floor, cap, treatment of households at or above the line | `[APPROVED 2026-12-06]` gap_closure (transfer = 1.0 x household shortfall, scaled down only if over budget), no floor or cap, households at or above the line get nothing, unused budget recorded (S3 spends about 49% of the budget on the base population) |
| D11 | Shock distribution, frequency, size, correlation across households and months | `[APPROVED 2026-12-06]` as an arbitrary assumption, not an estimate: each household-month, probability 0.10, size Uniform 5% to 20% of baseline consumption, independent across households and months, identical shocks in S0 to S3 within a replication |
| D11 | Consumption-response rule (how disposable resources become consumption) | `[APPROVED 2026-12-06]` consumption = max(0, baseline + shock + 0.75 x transfer); share 1.0 is a planned upper-bound sensitivity |
| D13 | Number of replications; sensitivity ranges for transfer, shock and response parameters | `[APPROVED 2026-12-06]` 10 replications for the main run, 3 for each population-variant replay (same budget, shocks and seeds); budget and share sensitivities planned |
| A3 | Payment timing within the month; shock timing relative to payment | `[PENDING]` |

Rule: until a decision is approved, code reads these from `configs/*.yaml` and every value in those files must carry
`status: dev_placeholder` or `status: approved`. Reported runs must contain no `dev_placeholder` values.
A transfer is never assumed to pass through one-for-one into consumption `[DOC]`.

## 5. Open questions for Person 1 / the team

1. **Q1, shock sign.** D15 describes shocks as zero or negative. That excludes positive income shocks. Confirm this is intended, or agree how positive shocks should appear.
2. **Q2, S3 and the Vulnerable group.** Eligibility includes Vulnerable households, whose consumption lies above the poverty line (HCP band: 1 to 1.5 times the line). A poverty-gap formula gives them a gap of zero. D10 must say whether they receive S3 transfers (and how) or are eligible but paid nothing.
3. **Q3, budget scale.** The budget is on a national weighted basis (D15). The real file represents 7,190,456 households; the mock has 20. The mock needs a separately scaled budget. Who sets the scale for mock runs?
4. **Q4, poverty line verification.** P1 reports the HCP lines. P2 will re-check the HCP source before S3 is implemented.
5. **Q5, separate repos.** The Master Document (section 11) assumes branches. We use separate repos with vendored contracts. Agree a re-sync rule (re-download at each milestone, update `SOURCE.md`).
6. **Q6, Python version.** P1 tested on Python 3.12; P2 uses 3.14.3 with the same pandas, numpy and pytest pins. Check that outputs are identical across versions at integration.

## 6. Model boundaries (draft, to be confirmed against the final design)

Required by Master section 6. Draft wording, to be checked once the behaviour rule exists:
the model does not represent labour-supply or migration responses, price effects, government budget feedback,
changes in eligibility during the year, take-up or administrative error, or general-equilibrium effects.

## 7. Change log

- 2026-11-29: file created from the Master Document, the Person 2 Guide and Person 1 commit 34b1e5b.
- 2026-11-29: shock generator added with a placeholder structure (Bernoulli x Uniform fraction, configs/shocks.yaml, status dev_placeholder). D11 is still pending; no value is an estimate.
- 2026-11-29: budget.py added (A10): weighted national budget basis, proportional scaling as a placeholder overrun rule, transfers rounded down to the cent. D9 (budget amount, schedule, overrun rule) is still pending; prioritisation is not implemented.
- 2026-11-29: scenarios.py added (A6-A9) with placeholder choices in configs/scenarios.yaml (budget-first split, equal monthly installments, S2 proportional to size, S3 total shortfall, zero-gap eligible households get nothing). Budget is null (D9 pending). D10 pending. Poverty lines are Person 1 values, not yet verified (Q4). budget.py fixed: float noise no longer flagged as scaling.
- 2026-12-03: Person 1 answers received. Q1: sign not imposed; real constraints are consumption_outcome >= 0 and disposable = baseline + shock + transfer. Q4: poverty lines 4,667 (urban) and 4,312 (rural) MAD per person per year verified by P2 on hcp.ma. Q6: both repos on Python 3.14. Q2: S3 pays only Pauvre is the P1 position; P2 confirmation pending (D10). D9 budget amount still pending.
- 2026-12-03: scenarios revised (defaults, not team decisions): S3 is formula-first (gap_closure: transfer = gap_multiple x household shortfall, scaled down only if over budget, unused budget recorded; budget_split kept as an option); S1/S2 stay budget-split; budget helper as a fraction of weighted annual consumption with a dev grid of 0.1%, 0.5% and 1% (dev_placeholder, not proposals); target pauvre_only added for Person 1 sensitivity D13a. D9 and D10 still pending.
- 2026-12-03: consumption.py added (A11) with a placeholder rule: consumption = max(0, baseline + shock + share x transfer); share is null (pending D11) with a dev grid of 0.5, 0.75 and 1.0 (1.0 is only an upper-bound sensitivity); shocks reduce consumption one-for-one (no savings buffer, credit or smoothing: an assumption). Floor at 0 per Person 1. D11 still pending.
- 2026-12-03: consumption.py added (A11) with a placeholder rule: consumption = max(0, baseline + shock + share x transfer); share is null (pending D11) with a dev grid of 0.5, 0.75 and 1.0 (1.0 is only an upper-bound sensitivity); shocks reduce consumption one-for-one (assumption). Mesa model added (household_agent.py, model.py, Mesa 3.5.4): one agent per household, 12 monthly steps, allocation and budget at institution level, matched shocks as input; tests check it equals the vectorized core exactly. D11 still pending.
- 2026-12-04: Mesa viewer added (Step 12): src/simulation/comparison.py (ComparisonModel: S0-S3 stepped together with the same shocks) and src/visualization/app.py (SolaraViz; run `solara run src/visualization/app.py`). Dev tool only: budget fraction and consumption share are slider placeholders (D9, D11); the on-screen indicators (household-weighted mean equivalised consumption, household share below the poverty line, monthly weighted transfers) are for monitoring, Person 1's analysis owns the official indicators. Extras in requirements-viz.txt.
- 2026-12-05: Step 13 tool layer added: src/agent_tools/core.py (plain functions: run_scenario, list_runs, get_budget_account, validate_output, read_assumptions) and src/agent_tools/server.py (FastMCP wrapper, stdio, mcp<2). Arguments are validated before anything runs; every attempt, including refused or failed ones, is appended to outputs/runs/registry.jsonl (the agents' run memory); report mode is refused on placeholders and on the mock. The tool guard on budget_fraction (0.0005 to 0.05) and replications (1 to 10) is a safety limit, not a policy range.
- 2026-12-05: Step 14 added: the Simulateur-Comportements as a LangGraph agent (src/agents/simulateur.py) over the MCP tools (src/agents/tools.py), Gemini behind one adapter (src/agents/llm.py, GEMINI_API_KEY and GEMINI_MODEL from the environment). Graph: recall (run registry = memory) -> agent <-> tools -> bookkeep -> gate. Tool refusals return to the model as text; the gate sends the agent back while a run of the session is unvalidated, then flags the session. The model never computes numbers. A refused value the user asked for is not substituted: the agent asks the user. Tests use a scripted model, so they check the graph, not how well Gemini picks tools; real transcripts are in outputs/transcripts (local).
- 2026-12-05: Step 15a added: the Rédacteur (src/agents/redacteur.py, grounding in src/agents/grounding.py, CLI tools/run_redacteur.py). The model writes {{key:format}} placeholders and never types a number; code inserts the values from tool outputs (get_budget_account, list_runs) and prepends a dev banner whenever a run is not reportable. A draft with a bare number, unknown key or unknown format is sent back (max 2 retries); if it never complies no report is produced. Known limit: numbers spelled out in words are not detected. The Rédacteur has a read-only tool subset (cannot launch runs). Scenario metrics (poverty, gap, Gini) are not available to it yet: they come from Person 1's Analyste.
- 2026-12-06: D9, D10, D11 and D13 approved with Person 1 (values in section 4). configs/*.yaml set to approved (budget 2,743,778,411.86 MAD per year, transfer consumption share 0.75). Runner: population variant name and population sha256 recorded in run_metadata; files named per variant. Final runs in report mode, validated with Person 1's validator: main run 10 replications (7,665,600 rows) and 3-replication replays for pauvre_seul, dam_sans_g9 and calage_taille, base seed 21. Population variant hashes are the CRLF versions of Person 1's files (his JSON hashes were computed on Windows).
