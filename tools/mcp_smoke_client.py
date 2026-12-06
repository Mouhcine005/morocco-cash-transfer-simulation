"""Talk to the MCP server over stdio WITHOUT any LLM (like the TP client, minus Gemini).
Usage (repo root, venv active):  python tools/mcp_smoke_client.py
"""
import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=["src/agent_tools/server.py"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            print("tools:", [t.name for t in (await s.list_tools()).tools])
            print("resources:", [str(r.uri) for r in (await s.list_resources()).resources])
            res = await s.call_tool("sim_run_scenario", {"budget_fraction": 0.005, "share": 0.75,
                                                     "replications": 1, "base_seed": 21})
            print("sim_run_scenario ->", res.content[0].text[:300])
            label = json.loads(res.content[0].text)["label"]
            acc = await s.call_tool("sim_get_budget_account", {"label": label, "scenario_id": "S3"})
            print("S3 account ->", acc.content[0].text[:300])
            print("validate ->", (await s.call_tool("sim_validate_output", {"label": label})).content[0].text)
            bad = await s.call_tool("sim_run_scenario", {"budget_fraction": 0.005, "share": 0.75,
                                                     "replications": 99, "base_seed": 1})
            print("bad call isError:", bad.isError, "|", bad.content[0].text[:200])
            print("runs:", len(json.loads((await s.call_tool("sim_list_runs", {})).content[0].text)) if False else
                  (await s.call_tool("sim_list_runs", {})).content[0].text[:120])


asyncio.run(main())
