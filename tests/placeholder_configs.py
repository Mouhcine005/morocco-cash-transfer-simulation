"""Placeholder copies of configs/*.yaml for tests of the pre-approval behaviour (refusals, pending values).

The repo configs are approved (D9-D11, 2026-12-06); tests that check that placeholders are refused must not
depend on that file, so they build the placeholder state explicitly here.
"""
import re
from pathlib import Path

_RULES = {
    "scenarios.yaml": [(r"(?m)^status: .*$", "status: dev_placeholder"),
                       (r"(?m)^annual_budget_mad: .*$", "annual_budget_mad: null")],
    "shocks.yaml": [(r"(?m)^status: .*$", "status: dev_placeholder")],
    "consumption.yaml": [(r"(?m)^status: .*$", "status: dev_placeholder"),
                         (r"(?m)^transfer_consumption_share: .*$", "transfer_consumption_share: null")],
}


def write_placeholder_configs(dst) -> str:
    dst = Path(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for name, rules in _RULES.items():
        text = Path("configs", name).read_text(encoding="utf-8")
        for pattern, replacement in rules:
            text, n = re.subn(pattern, replacement, text, count=1)
            assert n == 1, f"{name}: pattern not found: {pattern}"
        (dst / name).write_text(text, encoding="utf-8")
    return str(dst)
