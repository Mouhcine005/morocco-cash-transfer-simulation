"""Data layer of the dashboard: reads Person 1's exports and our own run files. No Streamlit in this module, so
everything here is tested without a browser. Every number shown by the app is read from a file or computed here
from files (means over replications, differences with S0): nothing is typed by hand.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pandas as pd

SCENARIO_LABELS = {"S0": "S0 · aucun transfert", "S1": "S1 · même somme", "S2": "S2 · selon la taille",
                   "S3": "S3 · ciblage des pauvres"}
DIMENSION_LABELS = {"urban_rural": "Milieu", "region": "Région", "household_size_group": "Taille du ménage",
                    "has_children": "Enfants", "eligible_baseline": "Éligibilité"}
METRIC_LABELS = {"poverty_headcount": "Taux de pauvreté", "poverty_gap": "Écart de pauvreté", "gini": "Indice de Gini",
                 "mean_equiv_consumption": "Consommation équivalente moyenne (MAD/mois)",
                 "recipients_count": "Bénéficiaires", "coverage_eligible": "Couverture des éligibles",
                 "inclusion_error": "Erreur d'inclusion", "exclusion_error": "Erreur d'exclusion",
                 "budget_utilization": "Part du budget utilisée", "fiscal_cost_annual": "Coût fiscal annuel (MAD)",
                 "poverty_gap_reduction_per_mad": "Réduction de l'écart par MAD dépensé"}
TARGETING_METRICS = ["recipients_count", "coverage_eligible", "inclusion_error", "exclusion_error",
                     "budget_utilization", "fiscal_cost_annual", "poverty_gap_reduction_per_mad"]
RUN_ID = re.compile(r"^R\d+$")


# ------------------------------------------------------------------------------------------- formatting (fr)
def fr(x: float, digits: int = 2) -> str:
    """12345.678 -> '12 345,68' (French decimal comma, narrow no-break space for thousands)."""
    return f"{x:,.{digits}f}".replace(",", "\u202f").replace(".", ",")


def fr_pct(x: float, digits: int = 2) -> str:
    return fr(x * 100, digits) + " %"


def fr_signed(x: float, digits: int = 2) -> str:
    return ("+" if x > 0 else "−" if x < 0 else "") + fr(abs(x), digits)


# ------------------------------------------------------------------------------------------------- loading
def default_data_dir(root: Path) -> Path:
    if os.environ.get("DASHBOARD_DATA_DIR"):
        return Path(os.environ["DASHBOARD_DATA_DIR"])
    candidates = [root / "analyse_population" / "resultats",                 # Person 1's published results
                  root / "analyse_population" / "data" / "processed",
                  root / "data" / "processed"]
    return next((c for c in candidates if (c / "scenario_metrics.csv").exists()), candidates[-1])


def _csv(path: Path) -> pd.DataFrame | None:
    return pd.read_csv(path) if path.exists() else None


def load_exports(data_dir: Path) -> dict:
    data_dir = Path(data_dir)
    meta_path = data_dir / "analysis_metadata.json"
    variants_path = next((p for p in (data_dir / "sensitivity" / "comparison_variants.csv",
                                      data_dir / "variantes" / "comparison_variants.csv") if p.exists()),
                         data_dir / "sensitivity" / "comparison_variants.csv")
    out = {"scenario": _csv(data_dir / "scenario_metrics.csv"), "groups": _csv(data_dir / "group_impacts.csv"),
           "variants": _csv(variants_path),
           "definitions": _csv(data_dir / "metric_definitions.csv"),
           "meta": json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else None}
    out["missing"] = [k for k in ("scenario", "groups", "variants", "definitions", "meta") if out[k] is None]
    return out


# ---------------------------------------------------------------------------------------------- aggregation
def pick_basis(df: pd.DataFrame, metric: str, wanted: str = "personne"):
    """Rows of one metric in the wanted weighting basis (falls back to the first basis that exists)."""
    rows = df[df["metric"] == metric]
    if rows.empty:
        return rows, None
    bases = [b for b in rows["weighting_basis"].dropna().unique()]
    chosen = next((b for b in bases if str(b).lower() == wanted.lower()), None) \
        or next((b for b in bases if str(b).lower().startswith(wanted.lower())), None) or bases[0]
    return rows[rows["weighting_basis"] == chosen], chosen


def scenario_stats(df: pd.DataFrame, metric: str, wanted: str = "personne") -> pd.DataFrame:
    """Per scenario: mean, min, max, std over replications (R1, R2, ...), number of replications, basis used."""
    rows, basis = pick_basis(df, metric, wanted)
    if rows.empty:
        return pd.DataFrame(columns=["mean", "min", "max", "std", "n_runs", "basis"])
    rows = rows[rows["run_id"].astype(str).str.match(RUN_ID)]
    g = rows.groupby("scenario_id")["value"]
    out = pd.DataFrame({"mean": g.mean(), "min": g.min(), "max": g.max(), "std": g.std(ddof=0), "n_runs": g.count()})
    out["basis"] = basis
    return out


def overview_table(df: pd.DataFrame, wanted: str = "personne") -> pd.DataFrame:
    """Headline indicators per scenario with the difference to S0 computed from the means."""
    cols = {}
    for m in ("poverty_headcount", "poverty_gap", "gini", "mean_equiv_consumption"):
        s = scenario_stats(df, m, wanted)
        if s.empty:
            continue
        cols[m] = s["mean"]
        if "S0" in s.index:
            cols[m + "_vs_S0"] = s["mean"] - s.loc["S0", "mean"]
            cols[m + "_rel_vs_S0"] = (s["mean"] / s.loc["S0", "mean"] - 1) if s.loc["S0", "mean"] else float("nan")
    return pd.DataFrame(cols).sort_index()


def headline_sentences(table: pd.DataFrame, consumed_share: float | None = None) -> list[str]:
    """French sentences built by code from the table (never typed numbers)."""
    out: list[str] = []
    if table.empty or "S0" not in table.index or "poverty_headcount" not in table:
        return out
    for sc in [s for s in table.index if s != "S0"]:
        h, hd = table.loc[sc, "poverty_headcount"], table.loc[sc, "poverty_headcount_vs_S0"]
        parts = [f"taux de pauvreté {fr_pct(h)} ({fr_signed(hd * 100)} pt par rapport à S0)"]
        if "poverty_gap" in table and "poverty_gap_rel_vs_S0" in table:
            parts.append(f"écart de pauvreté {fr(table.loc[sc, 'poverty_gap'], 5)} "
                         f"({fr_signed(table.loc[sc, 'poverty_gap_rel_vs_S0'] * 100, 1)} %)")
        out.append(f"**{SCENARIO_LABELS.get(sc, sc)}** : " + ", ".join(parts) + ".")
    flat = [sc for sc in table.index if sc != "S0" and abs(table.loc[sc, "poverty_headcount_vs_S0"]) < 1e-9]
    for sc in flat:
        gap = table.loc[sc, "poverty_gap_rel_vs_S0"] if "poverty_gap_rel_vs_S0" in table else float("nan")
        share = f" (part consommée du transfert : {fr(consumed_share, 2)})" if consumed_share else ""
        out.append(f"{SCENARIO_LABELS.get(sc, sc)} ne modifie pas le taux de pauvreté mais réduit sa profondeur "
                   f"({fr_signed(gap * 100, 1)} % d'écart){share} : le transfert qui comble l'écart, consommé en partie "
                   "seulement, ne fait franchir le seuil à aucun ménage. Effet mécanique de l'hypothèse de "
                   "consommation (D11), pas un constat de terrain.")
    return out


def targeting_table(df: pd.DataFrame, wanted: str = "personne") -> pd.DataFrame:
    cols = {}
    for m in TARGETING_METRICS:
        s = scenario_stats(df, m, wanted)
        if not s.empty:
            cols[m] = s["mean"]
    return pd.DataFrame(cols).sort_index()


def group_stats(g: pd.DataFrame, dimension: str, metric: str, wanted: str = "personne") -> pd.DataFrame:
    """Mean over replications of one metric by sub-group and scenario, with the low-sample flag (D12)."""
    dim = g[g["subgroup_dimension"] == dimension]
    rows, basis = pick_basis(dim.assign(weighting_basis=dim["weighting_basis"]), metric, wanted)
    if rows.empty:
        return pd.DataFrame(columns=["subgroup_value", "scenario_id", "mean", "low_sample", "basis"])
    rows = rows[rows["run_id"].astype(str).str.match(RUN_ID)]
    low = dim.groupby("subgroup_value")["notes"].apply(lambda s: s.fillna("").str.contains("effectif faible").any())
    out = rows.groupby(["subgroup_value", "scenario_id"])["value"].mean().rename("mean").reset_index()
    out["low_sample"] = out["subgroup_value"].map(low).fillna(False)
    out["basis"] = basis
    return out


def variant_table(v: pd.DataFrame, metric: str) -> pd.DataFrame:
    rows = v[v["metric"] == metric]
    keep = ["scenario_id"] + [c for c in rows.columns if c not in ("scenario_id", "metric") and not c.startswith("ecart_")]
    return rows[keep].set_index("scenario_id")


def best_scenario_per_variant(v: pd.DataFrame, metric: str = "poverty_gap") -> dict:
    """Which scenario among S1 to S3 has the lowest value of the metric, for the base and each variant."""
    t = variant_table(v, metric)
    t = t[t.index != "S0"]
    return {col: t[col].idxmin() for col in t.columns}


# -------------------------------------------------------------------------------- our own files (reports, agents)
def list_reports(root: Path) -> list[tuple[str, Path]]:
    base = Path(root) / "outputs" / "orchestration"
    found = sorted(base.glob("*/report.md"), key=lambda p: p.stat().st_mtime, reverse=True) if base.exists() else []
    return [(p.parent.name, p) for p in found]


def read_handoffs(root: Path, limit: int = 60) -> pd.DataFrame:
    path = Path(root) / "outputs" / "orchestration" / "memory.jsonl"
    rows = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    cols = ["at", "from", "status", "run_label", "population_variant", "reportable", "note"]
    return pd.DataFrame(rows[-limit:], columns=cols) if rows else pd.DataFrame(columns=cols)


def load_parameters(root: Path) -> dict:
    """Approved parameters read from the configs (None where a file is missing)."""
    import yaml
    out: dict = {}
    for name in ("scenarios", "shocks", "consumption"):
        p = Path(root) / "configs" / f"{name}.yaml"
        out[name] = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return out


def parameters_rows(params: dict) -> list[tuple[str, str]]:
    s, k, c = (params.get("scenarios") or {}), (params.get("shocks") or {}), (params.get("consumption") or {})
    rows = []
    if s:
        rows += [("Statut des paramètres", str(s.get("status"))),
                 ("Budget annuel (MAD, base nationale pondérée)", fr(s["annual_budget_mad"], 2) if s.get("annual_budget_mad") else "non fixé"),
                 ("Règle S2", str((s.get("s2") or {}).get("formula", s.get("s2_formula", "?")))),
                 ("Règle S3", str((s.get("s3") or {}).get("mode", s.get("s3_mode", "?"))))]
    if k:
        rows += [("Chocs : probabilité par ménage-mois", fr(k.get("monthly_probability", float("nan")), 2)),
                 ("Chocs : taille (part de la consommation de base)",
                  f"{fr_pct(k.get('size_fraction_min', 0), 0)} à {fr_pct(k.get('size_fraction_max', 0), 0)}")]
    if c and c.get("transfer_consumption_share") is not None:
        rows.append(("Part du transfert consommée", fr(c["transfer_consumption_share"], 2)))
    return rows
