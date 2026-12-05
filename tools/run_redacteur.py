"""Run the Rédacteur agent (Gemini + MCP tools). It writes a report whose numbers are inserted by code.

    python tools/run_redacteur.py "Write a short report on run_0004." --out outputs/reports/run_0004.md --transcript outputs/transcripts/red1.txt

Key and model come from .env or the session (see tools/run_simulateur.py). If the model cannot produce a
grounded draft within the allowed retries, NO report is written.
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
from src.agents.redacteur import build_redacteur_graph, initial_state  # noqa: E402
from src.agents.tools import load_mcp_tools  # noqa: E402


def _text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
    return str(content)


async def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("task")
    ap.add_argument("--population", default=None)
    ap.add_argument("--out", default=None, help="write the rendered report here (UTF-8)")
    ap.add_argument("--transcript", default=None)
    args = ap.parse_args()
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    lines: list[str] = []

    def emit(text: str = "") -> None:
        print(text)
        lines.append(text)

    tools = await load_mcp_tools({"CASH_SIM_POPULATION": args.population} if args.population else None)
    graph = build_redacteur_graph(make_llm(), tools, checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": str(uuid.uuid4())}, "recursion_limit": 80}
    final: dict = {}
    async for update in graph.astream(initial_state(args.task), config, stream_mode="updates"):
        for node, delta in update.items():
            delta = delta or {}
            for m in delta.get("messages", []):
                if getattr(m, "tool_calls", None):
                    for c in m.tool_calls:
                        emit(f"[{node}] model asks: {c['name']}({c['args']})")
                else:
                    emit(f"[{node}] {type(m).__name__}: {_text(m.content)}")
            if node == "check":
                final.update({k: v for k, v in delta.items() if k != "messages"})
    emit(f"\nStatus: {final.get('status')}")
    if final.get("problems"):
        emit(f"Problems: {final['problems']}")
    if final.get("report"):
        emit("\n===== REPORT (numbers inserted by code) =====\n" + final["report"])
        if args.out:
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(final["report"] + "\n", encoding="utf-8")
    else:
        emit("No report produced.")
    if args.transcript:
        Path(args.transcript).parent.mkdir(parents=True, exist_ok=True)
        Path(args.transcript).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
