"""Run the Simulateur agent with Gemini and the MCP tools, printing every step of the loop.

Put GEMINI_API_KEY and GEMINI_MODEL in the git-ignored file .env at the repo root (copy .env.example),
or set them in the PowerShell session; a value already set in the session wins over .env.
    python tools/run_simulateur.py "Run S0-S3 with a 0.5% budget, share 0.75, 2 replications, seed 21, and validate."

Runs are DEV runs (placeholders): the numbers are not results. Add --population to pick the file
(default: data/processed/population.csv, else the mock).
"""
import argparse
import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402

from src.agents.llm import make_llm  # noqa: E402
from src.agents.simulateur import build_simulateur_graph, initial_state  # noqa: E402
from src.agents.tools import load_mcp_tools  # noqa: E402


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


async def main() -> None:
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")   # never overrides variables already set
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # accents survive pipes on Windows
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("task", help="what the agent should do, in plain language")
    ap.add_argument("--population", default=None)
    ap.add_argument("--max-steps", type=int, default=12)
    ap.add_argument("--transcript", default=None, help="also write everything printed to this UTF-8 file")
    args = ap.parse_args()
    lines: list[str] = []

    def emit(text: str = "") -> None:
        print(text)
        lines.append(text)

    env = {"CASH_SIM_POPULATION": args.population} if args.population else None
    llm = make_llm()
    tools = await load_mcp_tools(env)
    emit(f"Tools discovered over MCP: {[t.name for t in tools]}")
    graph = build_simulateur_graph(llm, tools, max_steps=args.max_steps, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 80}

    final = None
    async for update in graph.astream(initial_state(args.task), config, stream_mode="updates"):
        for node, delta in update.items():
            for m in (delta or {}).get("messages", []):
                kind = type(m).__name__
                if getattr(m, "tool_calls", None):
                    for c in m.tool_calls:
                        emit(f"[{node}] model asks: {c['name']}({c['args']})")
                elif kind == "ToolMessage":
                    emit(f"[{node}] {m.name} -> {_text(m.content)}")
                else:
                    emit(f"[{node}] {kind}: {_text(m.content)}")
            if node in ("gate", "bookkeep") and delta:
                final = {**(final or {}), **{k: v for k, v in delta.items() if k != "messages"}}
    emit(f"\nSession: {final}")
    emit("DEV RUNS: placeholder parameters, these numbers are not results.")
    if args.transcript:
        Path(args.transcript).parent.mkdir(parents=True, exist_ok=True)
        Path(args.transcript).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
