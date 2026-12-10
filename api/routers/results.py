from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query

from api import ROOT
from api.services import results as service

router = APIRouter(prefix="/api")
Basis = Literal["personne", "ménage"]


def _call(function, *args, **kwargs):
    try:
        return function(ROOT, *args, **kwargs)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/results/overview")
def overview(basis: Basis = "personne", run: str | None = None):
    return _call(service.overview, basis, run)


@router.get("/results/targeting")
def targeting(basis: Basis = "personne"):
    return _call(service.targeting, basis)


@router.get("/results/groups")
def groups(
    dimension: str = Query("urban_rural", min_length=1, max_length=64),
    metric: str = Query("poverty_headcount", min_length=1, max_length=64),
    basis: Basis = "personne",
):
    return _call(service.groups, dimension, metric, basis)


@router.get("/results/variants")
def variants(metric: str = Query("poverty_gap", min_length=1, max_length=64)):
    return _call(service.variants, metric)


@router.get("/results/metrics/{metric}/replications")
def replications(metric: str, basis: Basis = "personne"):
    return _call(service.replications, metric, basis)


@router.get("/definitions")
def definitions():
    return _call(service.definitions)


@router.get("/provenance")
def provenance(metric: str = Query(..., min_length=1, max_length=64), basis: Basis = "personne"):
    return _call(service.provenance, metric, basis)
