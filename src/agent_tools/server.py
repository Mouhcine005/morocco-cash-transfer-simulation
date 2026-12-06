"""MCP server (Step 13): exposes src/agent_tools/core.py over stdio, like serveur_mcp.py in the MCP TP.

Run by an MCP client (see the TP client). Test without any model:
    python -c "import asyncio; from src.agent_tools.server import mcp; print([t.name for t in asyncio.run(mcp.list_tools())])"
stdout belongs to the protocol: log to stderr only, never print().
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from src.agent_tools import core  # noqa: E402

mcp = FastMCP("cash-transfer-sim")
CTX = core.ToolContext()


def log(msg: str) -> None:
    print(msg, file=sys.stderr)


@mcp.tool()
def sim_run_scenario(budget_fraction: float, share: float, replications: int, base_seed: int,
                     target: str = "eligible", mode: str = "dev",
                     population_variant: str | None = None) -> dict:
    """Run scenarios S0-S3 with matched shocks and record the run. budget_fraction: annual budget as a
    fraction of weighted annual consumption (DEV placeholder, e.g. 0.005). share: share of each transfer
    consumed in [0,1] (DEV placeholder). replications: 1..10. target: 'eligible' or 'pauvre_only'.
    mode 'dev' (placeholders, output is NOT a result) or 'report' (refused unless parameters are approved).
    In report mode budget and share come from the approved configs (the values passed here are ignored).
    population_variant: omit for the base population, or one of pauvre_seul, dam_sans_g9, enfants_18,
    calage_taille (Person 1 sensitivity populations).
    Returns the run label (e.g. run_0001) and file paths."""
    log(f"sim_run_scenario({budget_fraction}, {share}, {replications}, {base_seed}, {target}, {mode}, {population_variant})")
    return core.run_scenario(CTX, budget_fraction, share, replications, base_seed, target, mode, population_variant)


@mcp.tool()
def sim_list_runs() -> list:
    """List every recorded run attempt (label, mode, parameters, status, errors). This is the run registry."""
    return core.list_runs(CTX)


@mcp.tool()
def sim_get_budget_account(label: str, scenario_id: str, run_id: str = "R1") -> dict:
    """Budget accounting for one scenario (S0-S3) of one replication (R1, R2, ...) of a run label:
    intended and paid cost, utilisation, whether it was scaled down, recipients."""
    return core.get_budget_account(CTX, label, scenario_id, run_id)


@mcp.tool()
def sim_validate_output(label: str) -> dict:
    """Re-check a run's saved simulation_results file with Person 1's validator. Returns passed true/false
    and the problems found."""
    return core.validate_output(CTX, label)


@mcp.resource("docs://model_assumptions")
def model_assumptions() -> str:
    """Model assumptions and pending-decisions register (D9-D11 placeholders)."""
    return core.read_assumptions(CTX)


@mcp.prompt()
def simulateur_instructions() -> str:
    """Working rules for the behaviour-simulation agent."""
    return core.SIMULATEUR_PROMPT


if __name__ == "__main__":
    mcp.run(transport="stdio")
