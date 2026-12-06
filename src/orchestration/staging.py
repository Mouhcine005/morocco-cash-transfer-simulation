"""Staging: put the files of a run where Person 1's tools can read them.

His tools only read inside his own data/, outputs/ and docs/ folders (path guard), so the orchestrator copies
the run files of the registry into <p1_dir>/outputs/orchestration/<label>/ and checks that the population he has
is exactly the one the run was played on (sha256 from run_metadata). A wrong population is refused here, before
any analysis. Copies are done by code, never by a model.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path


class StagingError(RuntimeError):
    pass


@dataclass
class Staged:
    label: str
    results_rel: str          # paths relative to p1_dir, posix style (what his tools expect)
    metadata_rel: str
    population_rel: str
    export_rel: str
    annual_budget: float
    population_sha256: str
    population_variant: str
    reportable: bool
    results_sha256: str


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_if_needed(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size == src.stat().st_size and sha256(dst) == sha256(src):
        return
    shutil.copy2(src, dst)


def population_rel_for(variant: str) -> str:
    return "data/processed/population.csv" if variant in (None, "base") else \
        f"data/processed/sensitivity/population_{variant}.csv"


def stage_run(entry: dict, p1_dir: Path, repo_root: Path) -> Staged:
    label = entry["label"]
    results_src = repo_root / entry["results_path"]
    meta_src = repo_root / entry["metadata_path"]
    for p in (results_src, meta_src):
        if not p.exists():
            raise StagingError(f"{label}: file not found: {p}")
    meta = json.loads(meta_src.read_text(encoding="utf-8"))
    if meta.get("reportable") is not True:
        raise StagingError(f"{label}: run is not reportable (reportable != true); refused")
    pop = meta.get("population") or {}
    expected_sha, variant = pop.get("sha256"), pop.get("variant") or "base"
    if not expected_sha:
        raise StagingError(f"{label}: run_metadata has no population sha256")

    pop_rel = population_rel_for(variant)
    pop_dst = p1_dir / pop_rel
    if not pop_dst.exists():
        pop_src_rel = pop.get("path") or pop_rel
        pop_src = repo_root / pop_src_rel
        if not pop_src.exists():
            raise StagingError(f"{label}: population not found on Person 1's side ({pop_dst}) nor on ours ({pop_src})")
        pop_dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(pop_src, pop_dst)
    got = sha256(pop_dst)
    if got != expected_sha:
        raise StagingError(f"{label}: population on Person 1's side ({pop_rel}) has sha256 {got[:12]}..., "
                           f"the run was played on {expected_sha[:12]}...; refused")

    folder_rel = f"outputs/orchestration/{label}"
    results_dst = p1_dir / folder_rel / results_src.name
    meta_dst = p1_dir / folder_rel / meta_src.name
    _copy_if_needed(results_src, results_dst)
    _copy_if_needed(meta_src, meta_dst)
    return Staged(label=label, results_rel=f"{folder_rel}/{results_src.name}",
                  metadata_rel=f"{folder_rel}/{meta_src.name}", population_rel=pop_rel,
                  export_rel=f"{folder_rel}/export", annual_budget=float(meta["annual_budget_mad"]),
                  population_sha256=expected_sha, population_variant=variant, reportable=True,
                  results_sha256=sha256(results_dst))
