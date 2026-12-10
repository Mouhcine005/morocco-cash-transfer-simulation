"""Run the common graph end to end and SEE it work.

    python -m src.orchestration.run                      # real Gemini, latest validated reportable base run
    python -m src.orchestration.run --scripted-demo      # no LLM: replays prepared choices to show the whole plumbing
    python -m src.orchestration.run --run-label run_0005 --p1-dir analyse_population --publish

PowerShell (key and models in .env or environment variables, never in a file that is committed):
    $env:GEMINI_API_KEY = "..." ; $env:GEMINI_MODEL = "gemini-3.5-flash-lite"

What is displayed, live:
  [superviseur]  each decision of the supervisor with its reason, and each REFUSAL of a forbidden choice;
  [<agent>]      the tool calls the agent made, the results the tools returned, its short summary, then its hand-off
                 message (status ok / failed / refused);
  at the end     the status of the session and the report (every number inserted by code).
A readable log of the session is written to outputs/orchestration/<run>/session_<UTC time>.md.
Writing Person 1's export asks for YOUR approval in the terminal (--approve deny refuses every write).
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from src.agents.simulateur import parse_registry
from src.orchestration import demo, servers
from src.orchestration.events import EventSink
from src.orchestration.models import make_agent_llms, model_names
from src.orchestration.supervisor import (AGENTS, Ctx, build_orchestrator, default_memory_text, initial_state,
                                          make_runners)

RULE = "─" * 78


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


def web_approver(approval_dir: Path, sink: EventSink | None, p1_dir: Path, timeout_s: int = 300):
    """Wait for a local UI decision; timeout is a denial and approval tokens stay server-side."""
    approval_dir.mkdir(parents=True, exist_ok=True)

    def approve(request: dict) -> bool:
        approval_id = __import__("uuid").uuid4().hex
        args = request.get("args") or {}
        export_dir = str(args.get("out_dir", "data/processed"))
        files = [f"{export_dir}/{name}" for name in ("scenario_metrics.csv", "group_impacts.csv", "metric_definitions.csv", "analysis_metadata.json")]
        population_hash = None
        population_path = (p1_dir / str(args.get("population_path", ""))).resolve()
        try:
            if p1_dir.resolve() in population_path.parents and population_path.is_file():
                from src.orchestration.staging import sha256
                population_hash = sha256(population_path)
        except OSError:
            population_hash = None
        payload = {
            "approval_id": approval_id,
            "tool": request.get("tool", "ana_publish_metrics"),
            "summary": f"Publication des indicateurs du run {Path(str(args.get('simulation_path', ''))).parent.name or '—'}.",
            "files_to_write": files,
            "run_label": Path(str(args.get("simulation_path", ""))).parent.name,
            "population_sha256": population_hash,
            "preview": request.get("preview"),
            "args": args,
        }
        request_path = approval_dir / f"{approval_id}.request.json"
        response_path = approval_dir / f"{approval_id}.response.json"
        request_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        if sink:
            sink.emit("approval_request", approval_id=approval_id, tool=payload["tool"],
                      summary=payload["summary"], files_to_write=payload["files_to_write"], run_label=payload["run_label"])
        deadline = time.monotonic() + timeout_s
        decision = "deny"
        while time.monotonic() < deadline:
            try:
                response = json.loads(response_path.read_text(encoding="utf-8"))
                decision = response.get("decision", "deny") if response.get("approval_id") == approval_id else "deny"
                break
            except (OSError, json.JSONDecodeError):
                time.sleep(0.2)
        request_path.unlink(missing_ok=True)
        response_path.unlink(missing_ok=True)
        approved = decision == "approve"
        if sink:
            sink.emit("approval_response", approval_id=approval_id, decision=decision)
        return approved

    return approve


def session_log(label: str, models: dict, scripted: bool, final: dict, started: str) -> str:
    out = [f"# Session d'orchestration · run {label} · {started}", ""]
    if scripted:
        out += [f"> {demo.BANNER}", ""]
    out += ["Modèles : " + ", ".join(f"{a} = {m}" for a, m in models.items()), "",
            "## Décisions du superviseur", ""]
    out += [f"{i}. {t}" for i, t in enumerate(final.get("trace", []), 1)] or ["(aucune)"]
    out += ["", "## Travail des agents", ""]
    out += [line if line.startswith("##") else line for line in final.get("transcript", [])]
    out += ["", "## Messages entre agents (D18)", "", "| agent | statut | run | population | reportable | note |",
            "|---|---|---|---|---|---|"]
    out += [f"| {h['from']} | {h['status']} | {h.get('run_label')} | {h.get('population_variant')} | "
            f"{h.get('reportable')} | {h.get('note', '')} |" for h in final.get("handoffs", [])]
    out += ["", f"## Statut final : {final.get('status')}", ""]
    if final.get("report"):
        out += ["## Rapport", "", final["report"]]
    return "\n".join(out) + "\n"


def _iter_updates(update: dict):
    """(node, delta) pairs of one streamed update, without nodes that changed nothing: LangGraph reports a node
    that returned {} (the `finish` node after a provider error) as None, and None cannot be merged."""
    return [(node, delta) for node, delta in update.items() if delta]


async def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-label", default=None)
    ap.add_argument("--p1-dir", default=None, help="folder of Person 1's project (default: P1_DIR or analyse_population/)")
    ap.add_argument("--publish", action="store_true", help="also publish Person 1's export (needs your approval)")
    ap.add_argument("--approve", choices=["ask", "deny", "web"], default="ask")
    ap.add_argument("--approval-dir", type=Path, default=None, help=argparse.SUPPRESS)
    ap.add_argument("--session-id", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--no-generateur", action="store_true", help="skip the Générateur (no raw data / pyreadstat)")
    ap.add_argument("--scripted-demo", action="store_true", help="replay prepared choices: NO LLM is called")
    ap.add_argument("--no-events", action="store_true", help="disable the optional JSONL event journal")
    args = ap.parse_args(argv)

    p1_dir = Path(args.p1_dir).resolve() if args.p1_dir else servers.default_p1_dir()
    if not (p1_dir / "src" / "agents" / "mcp_server.py").exists():
        print(f"Person 1's project not found in {p1_dir} (expected src/agents/mcp_server.py). Use --p1-dir or P1_DIR.")
        return 2
    tools = await servers.load_all_tools(p1_dir, with_pop=not args.no_generateur)
    sim_tools, ana_tools, pop_tools = tools["sim"], tools["ana"], tools["pop"]
    print("Outils découverts :", sorted(t.name for t in sim_tools + ana_tools + pop_tools))
    if not args.no_generateur and not pop_tools:
        print(f"Le serveur de population n'a pas démarré ({tools['pop_error']}) : la chaîne tourne sans le Générateur. "
              "(pip install -r analyse_population/requirements.txt)")

    label = args.run_label or choose_label(parse_registry(await next(t for t in sim_tools if t.name == "sim_list_runs").ainvoke({})))
    if not label:
        print("No validated reportable base run in the registry. Run: python tools/register_final_runs.py")
        return 2

    load_dotenv(servers.REPO_ROOT / ".env")   # never overrides variables already set
    with_gen = bool(pop_tools)
    if args.scripted_demo:
        llms = demo.demo_llms(label, with_generateur=with_gen, publish=args.publish)
        models = {a: "scripté (aucun LLM)" for a in llms}
        print("\n" + demo.BANNER)
    else:
        llms = make_agent_llms()
        llms["generateur"] = llms.get("generateur", llms["analyste"])     # same model as the Analyste unless set
        models = model_names()
    print(f"\nRun analysé : {label} · chaîne : {' → '.join(a for a in AGENTS if a != 'generateur' or with_gen)}\n{RULE}")

    started = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sink = None if args.no_events else EventSink(label, servers.REPO_ROOT, session_id=args.session_id)
    approver = (ask_in_terminal if args.approve == "ask" else deny_all if args.approve == "deny"
                else web_approver(args.approval_dir or (servers.REPO_ROOT / "outputs" / "orchestration" / label / "approvals"), sink, p1_dir))
    ctx = Ctx(llms["supervisor"], sim_tools, ana_tools, label=label, p1_dir=p1_dir, repo_root=servers.REPO_ROOT,
              publish=args.publish, llms=llms, pop_tools=pop_tools,
              approver=approver,
              token_issuer=lambda rid: servers.approve_via_cli(rid, p1_dir))
    graph = build_orchestrator(llms["supervisor"], make_runners(ctx))
    if sink:
        sink.emit("session_start", mode="scripted_demo" if args.scripted_demo else "live", run_label=label,
                  chain=[a for a in AGENTS if a != "generateur" or with_gen], models=models, publish=args.publish)
    final: dict = {}
    seen_trace = 0
    config = {"recursion_limit": 100}
    if sink:
        config["callbacks"] = [sink]
    async for update in graph.astream(initial_state(default_memory_text()), config, stream_mode="updates"):
        for node, delta in _iter_updates(update):
            if not delta:
                continue
            if node == "supervisor":
                if sink and delta.get("_decision_event"):
                    sink.emit("supervisor_decision", **delta["_decision_event"])
                for line in (delta.get("trace") or [])[seen_trace:]:
                    print(f"[superviseur] {line}")
                seen_trace = len(delta.get("trace") or [])
            elif node in AGENTS and delta.get("handoffs"):
                new = (delta.get("transcript") or [])[len(final.get("transcript", [])):]
                print(f"[{node}] travail :")
                print("\n".join(l for l in new if not l.startswith("##")))
                h = delta["handoffs"][-1]
                print(f"[{node}] message → superviseur : {h['status'].upper()} · {h['note']}\n{RULE}")
            final = {**final, **delta}
    print(f"Statut final : {final.get('status')}")
    if sink:
        for handoff in final.get("handoffs", []):
            sink.emit("handoff", **handoff)
        sink.emit("session_end", status=final.get("status", "incomplete"))
    out = servers.REPO_ROOT / "outputs" / "orchestration" / label
    out.mkdir(parents=True, exist_ok=True)
    log = out / f"session_{started.replace(':', '')}.md"
    log.write_bytes(session_log(label, models, args.scripted_demo, final, started).encode("utf-8"))
    if final.get("report"):
        (out / "report.md").write_bytes(final["report"].encode("utf-8"))
        print(f"\n{final['report']}\n\nRapport : {out / 'report.md'}")
    print(f"Journal de session : {log}")
    return 0 if final.get("status") == "complete" else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
