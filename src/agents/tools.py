"""Tool loaders for the agents: the same four tools either over MCP (production) or in-process (tests).

load_mcp_tools: starts src/agent_tools/server.py as an MCP stdio server and discovers its tools
  dynamically (MultiServerMCPClient). Each call starts a fresh server process (stateless sessions).
build_local_tools: the same functions without MCP, for tests that must not spawn processes.
"""
from __future__ import annotations

import sys
from pathlib import Path

from langchain_core.tools import StructuredTool

from src.agent_tools import core

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_PATH = REPO_ROOT / "src" / "agent_tools" / "server.py"


async def load_mcp_tools(env: dict | None = None) -> list:
    """Discover the tools of our MCP server. `env` adds variables (e.g. CASH_SIM_POPULATION) to the server."""
    from langchain_mcp_adapters.client import MultiServerMCPClient
    client = MultiServerMCPClient({
        "cash-transfer-sim": {
            "transport": "stdio",
            "command": sys.executable,
            "args": [str(SERVER_PATH)],
            "cwd": str(REPO_ROOT),          # configs/ are read relatively
            "env": env,
        }
    })
    return await client.get_tools()


def build_local_tools(ctx: core.ToolContext) -> list[StructuredTool]:
    def sim_run_scenario(budget_fraction: float, share: float, replications: int, base_seed: int,
                         target: str = "eligible", mode: str = "dev",
                         population_variant: str | None = None) -> dict:
        """Run scenarios S0-S3 with matched shocks and record the run. budget_fraction: annual budget as a
        fraction of weighted annual consumption (DEV placeholder). share: share of each transfer consumed
        in [0,1] (DEV placeholder). replications: 1..10. target: 'eligible' or 'pauvre_only'. mode: 'dev' or
        'report' (refused unless parameters are approved). Returns the run label (e.g. run_0001)."""
        return core.run_scenario(ctx, budget_fraction, share, replications, base_seed, target, mode, population_variant)

    def sim_list_runs() -> list:
        """List every recorded run attempt (label, mode, parameters, status, errors): the run registry."""
        return core.list_runs(ctx)

    def sim_get_budget_account(label: str, scenario_id: str, run_id: str = "R1") -> dict:
        """Budget accounting for one scenario (S0-S3) of one replication (R1, R2, ...) of a run label."""
        return core.get_budget_account(ctx, label, scenario_id, run_id)

    def sim_validate_output(label: str) -> dict:
        """Re-check a run's saved simulation_results file with Person 1's validator. Returns passed true/false."""
        return core.validate_output(ctx, label)

    return [StructuredTool.from_function(f) for f in (sim_run_scenario, sim_list_runs, sim_get_budget_account, sim_validate_output)]
