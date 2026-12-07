"""Documented sensitivity configurations (D9, D11 and the S3 reading of D10).

Each sensitivity changes ONE parameter of the approved configs and keeps everything else (shocks, seeds, population).
They are run in report mode on the approved configs, with the change recorded in run_metadata["extra"]["sensitivity"]:
the file names carry the tag (simulation_results_<tag>.csv) and nothing is ever mixed with the main run.

  budget_025   annual budget x 0.5  (0.25% of weighted annual consumption)          D9 sensitivity
  budget_1pct  annual budget x 2    (1%)                                             D9 sensitivity
  share_1_0    transfer_consumption_share = 1.0 (every transferred MAD consumed)    D11 upper-bound sensitivity
  s3_grossup   S3 gap_multiple = 1 / share (transfer sized so that the CONSUMED part closes the gap)
               CHOSEN AFTER SEEING that S3 with gap_multiple 1.0 leaves the poverty headcount unchanged
               (consumed 0.75 x gap): it is a post-hoc sensitivity, never a replacement of the approved D10.
"""
from __future__ import annotations

from dataclasses import replace

NAMES = ("budget_025", "budget_1pct", "share_1_0", "s3_grossup")

POST_HOC = {"s3_grossup"}


def build(name: str, scn, con):
    """(scenario config, consumption config, metadata dict) for one sensitivity."""
    if name not in NAMES:
        raise ValueError(f"unknown sensitivity {name!r}; choose from {NAMES}")
    if scn.annual_budget_mad is None or con.transfer_consumption_share is None:
        raise ValueError("sensitivities start from the approved budget and share (D9, D11): approve the configs first")
    base = {"annual_budget_mad": scn.annual_budget_mad, "transfer_consumption_share": con.transfer_consumption_share,
            "s3_gap_multiple": scn.s3_gap_multiple}
    if name == "budget_025":
        scn2, con2, desc = replace(scn, annual_budget_mad=scn.annual_budget_mad * 0.5), con, "budget x 0.5 (0.25%)"
    elif name == "budget_1pct":
        scn2, con2, desc = replace(scn, annual_budget_mad=scn.annual_budget_mad * 2.0), con, "budget x 2 (1%)"
    elif name == "share_1_0":
        scn2, con2, desc = scn, replace(con, transfer_consumption_share=1.0), "transfer consumption share = 1.0"
    else:
        scn2 = replace(scn, s3_gap_multiple=1.0 / con.transfer_consumption_share)
        con2, desc = con, "S3 gap multiple = 1 / consumption share (post-hoc)"
    changed = {"annual_budget_mad": scn2.annual_budget_mad, "transfer_consumption_share": con2.transfer_consumption_share,
               "s3_gap_multiple": scn2.s3_gap_multiple}
    changed = {k: v for k, v in changed.items() if v != base[k]}
    return scn2, con2, {"name": name, "description": desc, "base_values": base, "changed": changed,
                        "chosen_after_seeing_results": name in POST_HOC}
