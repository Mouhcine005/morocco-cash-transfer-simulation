"""Run the common graph:  python -m src.orchestration.run [--run-label run_0005] [--p1-dir ..\\p1-repo] [--publish]

PowerShell (key and model in environment variables, never in a file):
    $env:GEMINI_API_KEY = "..." ; $env:GEMINI_MODEL = "gemini-3.5-flash-lite"
    python -m src.orchestration.run --p1-dir C:\\Users\\dell\\p1-repo
The default run is the latest validated, reportable base run of the registry. Writing Person 1's export asks for
YOUR approval in the terminal (--approve deny refuses every write).
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from dotenv import load_dotenv

from src.orchestration.models import make_agent_llms, model_names
from src.agents.simulateur import parse_registry
from src.orchestration import servers
from src.orchestration.supervisor import Ctx, build_orchestrator, default_memory_text, initial_state, make_runners


def choose_label(entries: list[dict]) -> str | None:
    good = [e for e in entries if e.get("status") == "ok" and e.get("mode") == "report"
            and e.get("reportable") is True and e.get("population_variant") in (None, "base")]
    return good[-1]["label"] if good else None


def ask_in_terminal(request: dict) -> bool:
    print("\n=== VALIDATION HUMAINE ===")
    print(f"L'agent demande d'écrire avec {request['tool']} :")
    print(json.dumps(request["args"], indent=1, ensure_ascii=False))
    return input("Autoriser cette écriture ? [o/N] ").strip().lower() in ("o", "oui", "y", "yes")


def deny_all(request: dict) -> bool:
    return False


async def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-label", default=None)
    ap.add_argument("--p1-dir", default=None, help="folder of Person 1's project (default: P1_DIR or analyse_population/)")
    ap.add_argument("--publish", action="store_true", help="also publish Person 1's export (needs your approval)")
    ap.add_argument("--approve", choices=["ask", "deny"], default="ask")
    args = ap.parse_args(argv)

    p1_dir = Path(args.p1_dir).resolve() if args.p1_dir else servers.default_p1_dir()
    if not (p1_dir / "src" / "agents" / "mcp_server.py").exists():
        print(f"Person 1's project not found in {p1_dir} (expected src/agents/mcp_server.py). Use --p1-dir or P1_DIR.")
        return 2
    sim_tools, ana_tools = await servers.load_tools(p1_dir)
    print("Outils découverts :", sorted(t.name for t in sim_tools + ana_tools))

    label = args.run_label or choose_label(parse_registry(await next(t for t in sim_tools if t.name == "sim_list_runs").ainvoke({})))
    if not label:
        print("No validated reportable base run in the registry. Run: python tools/register_final_runs.py")
        return 2
    print(f"Run analysé : {label}\n")

    load_dotenv(servers.REPO_ROOT / ".env")   # never overrides variables already set
    llms = make_agent_llms()                    # one model per agent (GEMINI_MODEL_<AGENT>, else GEMINI_MODEL)
    llm = llms["supervisor"]
    print("Modèles :", model_names())
    ctx = Ctx(llm, sim_tools, ana_tools, label=label, p1_dir=p1_dir, repo_root=servers.REPO_ROOT, publish=args.publish, llms=llms,
              approver=ask_in_terminal if args.approve == "ask" else deny_all,
              token_issuer=lambda rid: servers.approve_via_cli(rid, p1_dir))
    graph = build_orchestrator(llm, make_runners(ctx))
    final = None
    async for update in graph.astream(initial_state(default_memory_text()), {"recursion_limit": 80}, stream_mode="updates"):
        for node, delta in update.items():
            if node == "supervisor":
                print(f"[superviseur] {delta['trace'][-1] if delta.get('trace') else ''}")
            elif delta.get("handoffs"):
                h = delta["handoffs"][-1]
                print(f"[{node}] {h['status']} : {h['note']}")
            final = {**(final or {}), **delta}
    print(f"\nStatut final : {final.get('status') if final else '?'}")
    if final and final.get("report"):
        out = servers.REPO_ROOT / "outputs" / "orchestration" / label
        out.mkdir(parents=True, exist_ok=True)
        (out / "report.md").write_text(final["report"], encoding="utf-8")
        print(f"\n{final['report']}\n\nRapport enregistré : {out / 'report.md'}")
    return 0 if final and final.get("status") == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
