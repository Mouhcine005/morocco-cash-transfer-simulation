"""MCP connections of the common graph: our Simulateur server (sim_*) and Person 1's Analyste server (ana_*).

Each server runs as its own process with its own folder as working directory, so the two projects keep their
own `src` package and never collide, even though both are called `src`. Person 1's folder is given by --p1-dir
or the P1_DIR environment variable; his Python can be set with P1_PYTHON (default: the current interpreter).
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SIM_SERVER = REPO_ROOT / "src" / "agent_tools" / "server.py"


def default_p1_dir() -> Path:
    if os.environ.get("P1_DIR"):
        return Path(os.environ["P1_DIR"]).resolve()
    inside = REPO_ROOT / "analyse_population"
    return inside if inside.exists() else (REPO_ROOT.parent / "p1-repo").resolve()


def p1_python() -> str:
    return os.environ.get("P1_PYTHON") or sys.executable


SECRET_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


def server_env() -> dict:
    """Environment for the MCP server processes: everything except the model key (servers never call the model)."""
    return {k: v for k, v in os.environ.items() if k not in SECRET_VARS}


def connections(p1_dir: Path, with_pop: bool = False) -> dict:
    env = server_env()
    conn = {
        "sim": {"transport": "stdio", "command": sys.executable, "args": [str(SIM_SERVER)],
                "cwd": str(REPO_ROOT), "env": env},
        "ana": {"transport": "stdio", "command": p1_python(), "args": ["-m", "src.agents.mcp_server"],
                "cwd": str(p1_dir), "env": env},
    }
    if with_pop:        # Person 1's Générateur-Population tools (needs pyreadstat and the raw ENCDM files)
        conn["pop"] = {"transport": "stdio", "command": p1_python(), "args": ["-m", "src.agents.mcp_population_server"],
                       "cwd": str(p1_dir), "env": env}
    return conn


async def load_tools(p1_dir: Path) -> tuple[list, list]:
    """(sim tools, ana tools), discovered dynamically over MCP."""
    from langchain_mcp_adapters.client import MultiServerMCPClient
    client = MultiServerMCPClient(connections(p1_dir))
    sim = await client.get_tools(server_name="sim")
    ana = await client.get_tools(server_name="ana")
    return sim, ana


async def load_all_tools(p1_dir: Path, with_pop: bool = True) -> dict:
    """{"sim": [...], "ana": [...], "pop": [...]}. If the population server cannot start (no pyreadstat, no raw files),
    "pop" is empty and the chain simply runs without the Générateur: the reason is returned under "pop_error"."""
    from langchain_mcp_adapters.client import MultiServerMCPClient
    client = MultiServerMCPClient(connections(p1_dir, with_pop))
    out = {"sim": await client.get_tools(server_name="sim"), "ana": await client.get_tools(server_name="ana"),
           "pop": [], "pop_error": None}
    if with_pop:
        try:
            out["pop"] = await client.get_tools(server_name="pop")
        except Exception as err:     # a failing server must not block the rest of the chain
            out["pop_error"] = f"{type(err).__name__}: {str(err)[:200]}"
    return out


def approve_via_cli(request_id: str, p1_dir: Path) -> tuple[bool, str]:
    """Run Person 1's own approval command (python -m src.agents.confirm approve ID) in his folder.

    Only called AFTER a human said yes in the terminal. The model never sees or creates a token.
    """
    done = subprocess.run([p1_python(), "-m", "src.agents.confirm", "approve", request_id],
                          cwd=str(p1_dir), capture_output=True, text=True, env=server_env())
    return done.returncode == 0, (done.stdout + done.stderr).strip()
