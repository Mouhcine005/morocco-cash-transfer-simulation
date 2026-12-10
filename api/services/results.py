"""Read committed result exports through the Streamlit dashboard's data layer."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from src.dashboard import data as dashboard_data


def _stamp(directory: Path) -> tuple[tuple[str, int, int], ...]:
    candidates = (
        "scenario_metrics.csv", "group_impacts.csv", "metric_definitions.csv", "analysis_metadata.json",
        "variantes/comparison_variants.csv", "sensitivity/comparison_variants.csv",
    )
    rows = []
    for rel in candidates:
        path = directory / rel
        try:
            stat = path.stat()
            rows.append((rel, stat.st_mtime_ns, stat.st_size))
        except OSError:
            rows.append((rel, -1, -1))
    return tuple(rows)


@lru_cache(maxsize=8)
def _load_exports_cached(directory: str, stamp: tuple[tuple[str, int, int], ...]) -> dict:
    del stamp  # The cache key invalidates entries when any source file changes.
    return dashboard_data.load_exports(Path(directory))


def load_exports(root: Path) -> tuple[Path, dict]:
    directory = dashboard_data.default_data_dir(root)
    return directory, _load_exports_cached(str(directory.resolve()), _stamp(directory))


def require_export(exports: dict, key: str) -> pd.DataFrame:
    frame = exports.get(key)
    if frame is None:
        raise FileNotFoundError(f"Export manquant : {key}")
    return frame


def clean(value: Any) -> Any:
    """Convert NumPy/Pandas values to strict JSON values, replacing missing values with null."""
    if isinstance(value, dict):
        return {str(key): clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        try:
            return clean(value.item())
        except (TypeError, ValueError):
            pass
    return value


def frame_records(frame: pd.DataFrame, *, index_name: str | None = None) -> list[dict]:
    work = frame.reset_index() if index_name else frame.copy()
    if index_name and work.columns[0] == "index":
        work = work.rename(columns={"index": index_name})
    return [clean(record) for record in work.to_dict(orient="records")]


def result_label(root: Path, exports: dict) -> str | None:
    metadata = exports.get("meta") or {}
    run_path = root / "analyse_population" / "resultats" / "run_metadata_principal.json"
    if run_path.is_file():
        try:
            run = json.loads(run_path.read_text(encoding="utf-8"))
            for key in ("label", "run_label", "run_id"):
                if run.get(key):
                    return str(run[key])
        except (OSError, json.JSONDecodeError):
            pass
    registry = root / "outputs" / "runs" / "registry.jsonl"
    if registry.is_file():
        try:
            expected_reps = len(metadata.get("runs") or [])
            candidates = []
            for line in registry.read_text(encoding="utf-8").splitlines():
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                params = entry.get("params") or {}
                if (entry.get("reportable") and entry.get("mode") == "report"
                        and entry.get("population_variant", "base") == "base"
                        and params.get("replications") == expected_reps):
                    candidates.append(entry)
            if candidates:
                return str(candidates[-1].get("label"))
        except (OSError, UnicodeError):
            pass
    source = ((metadata.get("inputs") or {}).get("simulation_results") or {}).get("path", "")
    return Path(str(source).replace("\\", "/")).parent.name or None


def overview(root: Path, basis: str = "personne", run: str | None = None) -> dict:
    directory, exports = load_exports(root)
    scenario = require_export(exports, "scenario")
    label = result_label(root, exports)
    if run and label and run != label:
        raise LookupError(f"Le run {run} ne correspond pas aux exports publiés ({label}).")
    table = dashboard_data.overview_table(scenario, basis)
    metrics: dict[str, list[dict]] = {}
    for metric in ("poverty_headcount", "poverty_gap", "gini", "mean_equiv_consumption"):
        stats = dashboard_data.scenario_stats(scenario, metric, basis)
        if not stats.empty:
            metrics[metric] = frame_records(stats, index_name="scenario_id")
    params = dashboard_data.load_parameters(root)
    share = ((params.get("consumption") or {}).get("transfer_consumption_share"))
    gap_multiple = (((params.get("scenarios") or {}).get("s3") or {}).get("gap_multiple"))
    efficiency = dashboard_data.scenario_stats(scenario, "poverty_gap_reduction_per_mad", basis)
    s3_efficiency = efficiency.loc["S3", "mean"] if "S3" in efficiency.index else None
    metadata = exports.get("meta") or {}
    return clean({
        "run_label": label,
        "basis_requested": basis,
        "basis_used": next((rows[0]["basis"] for rows in metrics.values() if rows), None),
        "n_runs": int(scenario.loc[scenario["run_id"].astype(str).str.match(dashboard_data.RUN_ID), "run_id"].nunique()),
        "metrics": metrics,
        "table": frame_records(table, index_name="scenario_id"),
        "headlines": dashboard_data.headline_sentences(table, share),
        "s3_mechanics": {
            "gap_multiple": gap_multiple,
            "consumed_share": share,
            "remaining_shortfall_share": max(0.0, 1 - float(gap_multiple) * float(share)) if gap_multiple is not None and share is not None else None,
            "gap_reduction_per_mad": s3_efficiency,
        },
        "source_file": str((directory / "scenario_metrics.csv").relative_to(root)),
        "population_sha256": ((metadata.get("inputs") or {}).get("population") or {}).get("sha256"),
    })


def targeting(root: Path, basis: str = "personne") -> dict:
    directory, exports = load_exports(root)
    scenario = require_export(exports, "scenario")
    table = dashboard_data.targeting_table(scenario, basis)
    ranges = {
        metric: frame_records(dashboard_data.scenario_stats(scenario, metric, basis), index_name="scenario_id")
        for metric in dashboard_data.TARGETING_METRICS
        if not dashboard_data.scenario_stats(scenario, metric, basis).empty
    }
    return clean({
        "basis_requested": basis,
        "table": frame_records(table, index_name="scenario_id"),
        "ranges": ranges,
        "source_file": str((directory / "scenario_metrics.csv").relative_to(root)),
    })


def groups(root: Path, dimension: str, metric: str, basis: str = "personne") -> dict:
    directory, exports = load_exports(root)
    group_frame = require_export(exports, "groups")
    if dimension not in dashboard_data.DIMENSION_LABELS:
        raise ValueError(f"Dimension inconnue : {dimension}")
    if metric not in ("poverty_headcount", "poverty_gap", "gini", "mean_equiv_consumption"):
        raise ValueError(f"Indicateur inconnu : {metric}")
    values = dashboard_data.group_stats(group_frame, dimension, metric, basis)
    return clean({
        "dimension": dimension,
        "metric": metric,
        "basis_requested": basis,
        "basis_used": values["basis"].iloc[0] if not values.empty else None,
        "rows": frame_records(values),
        "source_file": str((directory / "group_impacts.csv").relative_to(root)),
    })


def variants(root: Path, metric: str = "poverty_gap") -> dict:
    directory, exports = load_exports(root)
    variant_frame = require_export(exports, "variants")
    table = dashboard_data.variant_table(variant_frame, metric)
    return clean({
        "metric": metric,
        "table": frame_records(table, index_name="scenario_id"),
        "best_scenario": dashboard_data.best_scenario_per_variant(variant_frame, metric) if not table.empty else {},
        "source_file": next((str(path.relative_to(directory)) for path in (
            directory / "variantes" / "comparison_variants.csv",
            directory / "sensitivity" / "comparison_variants.csv",
        ) if path.is_file()), None),
    })


def replications(root: Path, metric: str, basis: str = "personne") -> dict:
    directory, exports = load_exports(root)
    scenario = require_export(exports, "scenario")
    rows, basis_used = dashboard_data.pick_basis(scenario, metric, basis)
    rows = rows[rows["run_id"].astype(str).str.match(dashboard_data.RUN_ID)]
    records = frame_records(rows[["run_id", "scenario_id", "value"]].sort_values(["scenario_id", "run_id"]))
    return clean({
        "metric": metric,
        "basis_requested": basis,
        "basis_used": basis_used,
        "rows": records,
        "source_file": str((directory / "scenario_metrics.csv").relative_to(root)),
    })


def definitions(root: Path) -> dict:
    directory, exports = load_exports(root)
    frame = require_export(exports, "definitions")
    return {"rows": frame_records(frame), "source_file": str((directory / "metric_definitions.csv").relative_to(root))}


def provenance(root: Path, metric: str, basis: str = "personne") -> dict:
    directory, exports = load_exports(root)
    scenario = require_export(exports, "scenario")
    rows, used = dashboard_data.pick_basis(scenario, metric, basis)
    count = int(rows.loc[rows["run_id"].astype(str).str.match(dashboard_data.RUN_ID), "run_id"].nunique())
    metadata = exports.get("meta") or {}
    params = dashboard_data.load_parameters(root)
    config_status = [
        (params.get(name) or {}).get("status")
        for name in ("scenarios", "shocks", "consumption")
        if params.get(name)
    ]
    return clean({
        "metric": metric,
        "run_label": result_label(root, exports),
        "weighting_basis": used,
        "replication_count": count,
        "population_sha256": ((metadata.get("inputs") or {}).get("population") or {}).get("sha256"),
        "config_status": "approved" if config_status and all(x == "approved" for x in config_status) else "incomplet",
        "source_file": str((directory / "scenario_metrics.csv").relative_to(root)),
    })
