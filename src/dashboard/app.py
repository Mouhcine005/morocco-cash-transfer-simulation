"""Tableau de bord (Person 2): scenarios S0-S3, targeting, sub-groups, sensitivities, report and agent hand-offs.

Run (repo root, venv active):   streamlit run src/dashboard/app.py
Data: Person 1's exports (scenario_metrics.csv, group_impacts.csv, sensitivity/comparison_variants.csv,
analysis_metadata.json). Folder: DASHBOARD_DATA_DIR, else analyse_population/data/processed, else data/processed;
it can also be typed in the sidebar. The app computes nothing by itself beyond means and differences read from files.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import plotly.express as px  # noqa: E402
import plotly.graph_objects as go  # noqa: E402
import streamlit as st  # noqa: E402

from src.dashboard import data as D  # noqa: E402

st.set_page_config(page_title="Transferts monétaires · Maroc · ENCDM 2014", layout="wide")


def _full_width() -> dict:
    """Full-width display on old and new Streamlit (use_container_width is being replaced by width='stretch')."""
    probe = st.empty()
    try:
        probe.dataframe([[0]], width="stretch")
        probe.plotly_chart(go.Figure(), width="stretch")
        return {"width": "stretch"}
    except Exception:
        return {"use_container_width": True}
    finally:
        probe.empty()


FULL = _full_width()


@st.cache_data(show_spinner=False)
def cached_exports(folder: str) -> dict:
    return D.load_exports(Path(folder))


def range_bar(stats, title: str, digits: int, percent: bool = False):
    """Bars = mean over replications; whiskers = min to max."""
    idx = list(stats.index)
    fig = go.Figure(go.Bar(
        x=[D.SCENARIO_LABELS.get(s, s) for s in idx], y=stats["mean"],
        error_y=dict(type="data", symmetric=False, array=stats["max"] - stats["mean"], arrayminus=stats["mean"] - stats["min"]),
        text=[D.fr_pct(v, digits) if percent else D.fr(v, digits) for v in stats["mean"]], textposition="outside"))
    fig.update_layout(title=title, yaxis_title=None, margin=dict(t=50, b=20), height=340,
                      yaxis_tickformat=".1%" if percent else None)
    return fig


# --------------------------------------------------------------------------------------------------- sidebar
st.sidebar.header("Données")
folder = st.sidebar.text_input("Dossier des exports de la Personne 1", value=str(D.default_data_dir(ROOT)))
basis = st.sidebar.radio("Base de pondération", ["personne", "ménage"], index=0,
                         help="Taux de pauvreté, écart et Gini : par personne (poids individuels) ou par ménage.")
exports = cached_exports(folder)

st.title("Évaluation d'impact de transferts monétaires par simulation multi-agents")
st.caption("Projet 49 · Maroc · ENCDM 2014 · Résultats conditionnels aux données et aux hypothèses : ce ne sont ni des "
           "estimations causales ni des prévisions.")

if exports["scenario"] is None:
    st.error(f"Fichier introuvable : {Path(folder) / 'scenario_metrics.csv'}. Indiquez le dossier des exports de la "
             "Personne 1 dans la barre latérale (ou la variable DASHBOARD_DATA_DIR).")
    st.stop()

meta = exports["meta"] or {}
if meta.get("mode") and meta["mode"] != "réel":
    st.warning(f"Les exports sont en mode « {meta['mode']} » : ce ne sont pas des résultats réels.")
sc = exports["scenario"]
runs = sorted(set(sc["run_id"].astype(str)[sc["run_id"].astype(str).str.match(D.RUN_ID)]))
params = D.load_parameters(ROOT)
share = ((params.get("consumption") or {}).get("transfer_consumption_share"))

tabs = st.tabs(["Vue d'ensemble", "Ciblage et coût", "Sous-groupes", "Sensibilités", "Rapport et agents", "Hypothèses"])

# ------------------------------------------------------------------------------------------------ overview
with tabs[0]:
    table = D.overview_table(sc, basis)
    st.caption(f"{len(runs)} réplications · base {basis} · barres : moyenne ; traits : minimum à maximum des réplications.")
    cols = st.columns(len(table.index) or 1)
    for col, s in zip(cols, table.index):
        with col:
            h = table.loc[s, "poverty_headcount"]
            d = table.loc[s, 'poverty_headcount_vs_S0'] * 100
            delta = None if s == "S0" else f"{D.fr_signed(d)} pt".replace("−", "-")
            st.metric(D.SCENARIO_LABELS.get(s, s), D.fr_pct(h), delta=delta,
                      delta_color="off" if (s != "S0" and abs(d) < 0.005) else "inverse")
    for sentence in D.headline_sentences(table, share):
        st.markdown("- " + sentence)
    c1, c2, c3 = st.columns(3)
    for col, (metric, digits, pct) in zip((c1, c2, c3), (("poverty_headcount", 2, True), ("poverty_gap", 5, False),
                                                         ("gini", 4, False))):
        stats = D.scenario_stats(sc, metric, basis)
        if not stats.empty:
            col.plotly_chart(range_bar(stats, D.METRIC_LABELS[metric], digits, pct), **FULL)

# --------------------------------------------------------------------------------------------- targeting
with tabs[1]:
    t = D.targeting_table(sc, basis)
    if t.empty:
        st.info("Pas d'indicateurs de ciblage dans les exports.")
    else:
        view = t.rename(columns=D.METRIC_LABELS).rename(index=D.SCENARIO_LABELS)
        st.dataframe(view.style.format(lambda v: D.fr(v, 4) if abs(v) < 100 else D.fr(v, 0)), **FULL)
        for metric in ("budget_utilization", "poverty_gap_reduction_per_mad"):
            stats = D.scenario_stats(sc, metric, basis)
            stats = stats[stats.index != "S0"]
            if not stats.empty:
                st.plotly_chart(range_bar(stats, D.METRIC_LABELS[metric], 4, metric == "budget_utilization"),
                                **FULL)
        st.caption("S3 ne dépense qu'une partie du budget par construction (il ne cible que les ménages pauvres) : "
                   "comparez les scénarios aussi par MAD dépensé.")

# ---------------------------------------------------------------------------------------------- sub-groups
with tabs[2]:
    g = exports["groups"]
    if g is None:
        st.info("group_impacts.csv absent.")
    else:
        dims = [d for d in D.DIMENSION_LABELS if d in set(g["subgroup_dimension"])]
        d1, d2 = st.columns(2)
        dim = d1.selectbox("Dimension", dims, format_func=D.DIMENSION_LABELS.get)
        metric = d2.selectbox("Indicateur", ["poverty_headcount", "poverty_gap", "gini", "mean_equiv_consumption"],
                              format_func=D.METRIC_LABELS.get)
        gs = D.group_stats(g, dim, metric, basis)
        if gs.empty:
            st.info("Aucune valeur pour cette combinaison.")
        else:
            gs["Groupe"] = gs["subgroup_value"] + gs["low_sample"].map({True: " ⚠", False: ""})
            gs["Scénario"] = gs["scenario_id"].map(D.SCENARIO_LABELS)
            st.plotly_chart(px.bar(gs, x="Groupe", y="mean", color="Scénario", barmode="group",
                                   labels={"mean": D.METRIC_LABELS[metric]}), **FULL)
            if gs["low_sample"].any():
                st.warning("⚠ Groupes de moins de 500 ménages non pondérés : résultats instables (D12), jamais supprimés.")
            pivot = gs.pivot(index="Groupe", columns="Scénario", values="mean")
            st.dataframe(pivot.style.format(lambda v: D.fr(v, 5)), **FULL)

# ------------------------------------------------------------------------------------------- sensitivities
with tabs[3]:
    v = exports["variants"]
    if v is None:
        st.info("sensitivity/comparison_variants.csv absent.")
    else:
        metric = st.selectbox("Indicateur", ["poverty_gap", "poverty_headcount", "gini"], format_func=D.METRIC_LABELS.get,
                              key="variant_metric")
        vt = D.variant_table(v, metric)
        st.dataframe(vt.rename(index=D.SCENARIO_LABELS).style.format(lambda x: D.fr(x, 5)), **FULL)
        long = vt.reset_index().melt(id_vars="scenario_id", var_name="Population", value_name="valeur")
        long["Scénario"] = long["scenario_id"].map(D.SCENARIO_LABELS)
        st.plotly_chart(px.bar(long, x="Population", y="valeur", color="Scénario", barmode="group",
                               labels={"valeur": D.METRIC_LABELS[metric]}), **FULL)
        best = D.best_scenario_per_variant(v, "poverty_gap")
        st.markdown("**Scénario qui réduit le plus l'écart de pauvreté (parmi S1 à S3)** : "
                    + " · ".join(f"{k} : {b}" for k, b in best.items()))
        if len(set(best.values())) > 1:
            st.warning("Le scénario le plus efficace sur l'écart n'est pas le même dans toutes les variantes : "
                       "la conclusion dépend du choix de construction de la population (voir la variante qui diffère).")
        st.caption("Sensibilités sur le budget, la part consommée et S3 (budget ×0,5 et ×2, part 1,0, S3 majoré) : "
                   "traitées par l'analyse de la Personne 1 dès que leurs exports sont publiés.")

# ------------------------------------------------------------------------------------- report and agents
with tabs[4]:
    reports = D.list_reports(ROOT)
    if reports:
        label = st.selectbox("Rapport rédigé par le Rédacteur", [r[0] for r in reports])
        path = dict(reports)[label]
        st.markdown(path.read_text(encoding="utf-8"))
        st.caption("Chaque chiffre de ce rapport a été inséré par le code à partir des sorties d'outils ; "
                   "le modèle n'écrit aucun nombre.")
    else:
        st.info("Aucun rapport dans outputs/orchestration/. Lancez : python -m src.orchestration.run")
    h = D.read_handoffs(ROOT)
    st.subheader("Messages entre agents (mémoire partagée)")
    if h.empty:
        st.caption("Aucune session enregistrée.")
    else:
        st.dataframe(h.iloc[::-1], **FULL, hide_index=True)
    st.caption("Superviseur (Gemini) → Simulateur → Analyste → Rédacteur. Le superviseur choisit l'agent suivant ; "
               "le code n'autorise que les choix possibles ; les écritures demandent une validation humaine.")

# ----------------------------------------------------------------------------------------------- assumptions
with tabs[5]:
    st.subheader("Paramètres du modèle")
    rows = D.parameters_rows(params)
    if rows:
        st.table({"Paramètre": [r[0] for r in rows], "Valeur": [r[1] for r in rows]})
    st.caption("Ces valeurs sont des hypothèses de travail, pas des estimations.")
    if meta:
        st.subheader("Provenance des résultats")
        inputs = meta.get("inputs", {})
        st.markdown(
            f"- Exports générés le {meta.get('generated_at', '?')} · mode : {meta.get('mode', '?')}\n"
            f"- Réplications : {len(meta.get('runs', []))} · scénarios : {', '.join(meta.get('scenarios', []))}\n"
            f"- Base personne : {meta.get('person_basis', '?')}\n"
            f"- Population : {(inputs.get('population') or {}).get('sha256', '?')[:16]}… "
            f"({meta.get('input_rows', {}).get('population', '?')} ménages)\n"
            f"- Simulation : {(inputs.get('simulation_results') or {}).get('sha256', '?')[:16]}… "
            f"({meta.get('input_rows', {}).get('simulation_results', '?')} lignes)")
    if exports["definitions"] is not None:
        with st.expander("Définitions des indicateurs"):
            st.dataframe(exports["definitions"], **FULL, hide_index=True)
    st.subheader("Simulation Mesa")
    st.code("solara run src/visualization/app.py", language="powershell")
    st.caption("Visualiseur de développement (S0 à S3 côte à côte, mêmes chocs). Les indicateurs officiels sont ceux de "
               "l'analyse de la Personne 1.")
