"""Common graph: a language-model SUPERVISOR chooses which agent works next; code enforces what is allowed.

Graph:  START -> supervisor -> (simulateur | analyste | redacteur) -> supervisor ... -> finish -> END
  supervisor : Gemini reads the state (what is done, the last hand-offs, the memory of earlier sessions, refusals)
               and chooses the next agent by calling the tool Route(next, reason). Autonomy is real: the model decides.
  specialists: four agents, each with its own tools and prompt:
               generateur  - checks the raw ENCDM data and that the population can be rebuilt identically (pop_*, Person 1)
               simulateur  - checks a registered run with our MCP tools (sim_*)
               analyste    - runs Person 1's analysis tools (ana_*), human approval for writes
               redacteur   - writes the report; every number is inserted by code (number grounding)
  GUARDRAILS IN CODE, not in the prompt (allowed_next): an agent can only be chosen when its precondition holds
               (analyste only after a validated reportable run, redacteur only after a successful analysis, FINISH only
               after the report or when nothing else is possible), each agent at most twice, a step limit, and a refusal
               loop: a forbidden choice is sent back to the model with the list of allowed agents (FEEDBACK LOOP);
               after max_invalid refusals the session stops.
  MEMORY     : hand-offs (decision D18) are appended to outputs/orchestration/memory.jsonl and read at the next start.
The supervisor never touches data. Numbers come from tested code through the tools.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Awaitable, Callable, Literal, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from src.agents import redacteur as red
from src.agents import simulateur as sim
from src.agents.grounding import build_facts
from src.orchestration import analyste as ana
from src.orchestration import generateur as gen
from src.orchestration import trace
from src.orchestration.handoff import append_memory, make_handoff, summarize_memory
from src.orchestration.staging import StagingError, sha256, stage_run

AGENTS = ("generateur", "simulateur", "analyste", "redacteur")      # order of the chain
PIPELINE_3 = AGENTS[1:]                                              # without the Générateur (no raw data / pyreadstat)
MAX_ATTEMPTS = 2

SUPERVISOR_PROMPT = (
    "Tu es le Superviseur d'un système multi-agents d'évaluation d'impact de transferts monétaires (projet 49). "
    "Agents : « generateur » (contrôle les microdonnées ENCDM et vérifie que la population peut être reconstruite à "
    "l'identique), « simulateur » (vérifie un run enregistré avec les outils de simulation), « analyste » (calcule les "
    "indicateurs de pauvreté, d'écart, de Gini et de ciblage avec les outils de la Personne 1) et « redacteur » "
    "(rédige le rapport à partir des sorties d'outils). À chaque tour, choisis le prochain agent en appelant l'outil "
    "Route(next, reason). Tu ne calcules rien et tu ne touches à aucune donnée. Seuls les agents listés comme "
    "« autorisés » peuvent être choisis. Utilise FINISH quand le rapport est rédigé, ou quand aucun agent n'est "
    "utilisable. Si un agent a échoué, tu peux le relancer une fois s'il est encore autorisé ; sinon explique et FINISH. "
    "La MÉMOIRE des sessions précédentes est un simple contexte : l'état de la session courante et la liste des "
    "agents autorisés priment toujours sur elle."
)


class Route(BaseModel):
    """Choix du prochain agent."""
    next: Literal["generateur", "simulateur", "analyste", "redacteur", "FINISH"] = Field(description="prochain agent ou FINISH")
    reason: str = Field(description="raison du choix, en une phrase")


class OrchState(TypedDict):
    handoffs: list[dict]
    trace: list[str]
    analysis: dict
    entry: dict
    staged: dict
    report: str
    steps: int
    invalid: int
    status: str
    next: str
    memory: str
    transcript: list[str]


def initial_state(memory_text: str = "") -> OrchState:
    return {"handoffs": [], "trace": [], "analysis": {}, "entry": {}, "staged": {}, "report": "", "steps": 0,
            "invalid": 0, "status": "running", "next": "", "memory": memory_text, "transcript": []}


def _attempts(handoffs: list[dict], agent: str) -> int:
    return sum(1 for h in handoffs if h["from"] == agent)


def _done(handoffs: list[dict], agent: str) -> bool:
    return any(h["from"] == agent and h["status"] == "ok" for h in handoffs)


def allowed_next(handoffs: list[dict], pipeline: tuple = AGENTS) -> list[str]:
    """Which agents may be chosen now. Pure function: this is the guardrail the model cannot talk its way past.

    An agent of the chain is allowed when every agent before it has finished OK, it has not finished OK itself and it
    has been tried fewer than MAX_ATTEMPTS times. FINISH is allowed after the last agent, or when nothing else is possible.
    """
    allowed: list[str] = []
    for i, agent in enumerate(pipeline):
        before_done = all(_done(handoffs, a) for a in pipeline[:i])
        if before_done and not _done(handoffs, agent) and _attempts(handoffs, agent) < MAX_ATTEMPTS:
            allowed.append(agent)
    if _done(handoffs, pipeline[-1]) or not allowed:
        allowed.append("FINISH")
    return allowed


def state_summary(state: OrchState, allowed: list[str]) -> str:
    lines = [state["memory"] or "MEMORY (earlier sessions): empty.", "", "ÉTAT DE LA SESSION :"]
    if not state["handoffs"]:
        lines.append("- aucun agent n'a encore travaillé.")
    for h in state["handoffs"]:
        lines.append(f"- {h['from']} : {h['status']} (run {h.get('run_label')}, reportable={h.get('reportable')}) "
                     f"{h.get('note', '')}".rstrip())
    if state["trace"]:
        lines += ["", "HISTORIQUE DES CHOIX :"] + [f"- {t}" for t in state["trace"][-6:]]
    lines += ["", f"AGENTS AUTORISÉS MAINTENANT : {allowed}", "Appelle Route(next, reason)."]
    return "\n".join(lines)


def parse_route(reply: AIMessage) -> tuple[str | None, str]:
    for tc in getattr(reply, "tool_calls", None) or []:
        if str(tc.get("name", "")).lower() == "route":
            args = tc.get("args") or {}
            return args.get("next"), str(args.get("reason", ""))
    return None, ""


Runner = Callable[[OrchState], Awaitable[tuple[dict, dict]]]


def build_orchestrator(llm, runners: dict[str, Runner], *, max_steps: int = 10, max_invalid: int = 3,
                       memory_text: str | None = None, checkpointer=None):
    pipeline = tuple(a for a in AGENTS if a in runners)       # the chain actually available (e.g. no generateur)
    llm_route = llm.bind_tools([Route])

    async def supervisor(state: OrchState) -> dict:
        if state["steps"] >= max_steps:
            return {"status": "step_limit", "next": "FINISH",
                    "trace": state["trace"] + [f"limite de {max_steps} décisions atteinte"]}
        allowed = allowed_next(state["handoffs"], pipeline)
        try:
            reply = await llm_route.ainvoke([SystemMessage(content=SUPERVISOR_PROMPT),
                                             HumanMessage(content=state_summary(state, allowed))])
        except Exception as err:        # provider error after the adapter's retries: end the session, never crash
            return {"status": "stopped_model_error", "next": "FINISH", "steps": state["steps"] + 1,
                    "trace": state["trace"] + [f"erreur du modèle du superviseur : {type(err).__name__}: {str(err)[:160]}"]}
        choice, reason = parse_route(reply)
        steps = state["steps"] + 1
        if choice not in allowed:
            invalid = state["invalid"] + 1
            decision_event = {"allowed": allowed, "choice": choice, "reason": reason,
                              "accepted": False, "refusal_count": invalid}
            what = "réponse sans appel Route" if choice is None else f"choix refusé : {choice!r}"
            trace = state["trace"] + [f"{what}. Autorisés : {allowed}"]
            if invalid >= max_invalid:
                return {"invalid": invalid, "steps": steps, "trace": trace, "next": "FINISH",
                        "status": "stopped_invalid_routes", "_decision_event": decision_event}
            return {"invalid": invalid, "steps": steps, "trace": trace, "next": "retry",
                    "_decision_event": decision_event}
        decision_event = {"allowed": allowed, "choice": choice, "reason": reason,
                          "accepted": True, "refusal_count": state["invalid"]}
        return {"steps": steps, "next": choice, "trace": state["trace"] + [f"{choice} : {reason}".rstrip(" :")],
                "_decision_event": decision_event}

    def route_after_supervisor(state: OrchState) -> str:
        return state["next"] if state["next"] in (*pipeline, "FINISH", "retry") else "FINISH"

    def make_node(name: str):
        async def node(state: OrchState) -> dict:
            try:
                handoff, extras = await runners[name](state)
            except Exception as err:                   # a crashing agent must not crash the session
                handoff, extras = make_handoff(name, "failed", note=f"{type(err).__name__}: {err}"), {}
            lines = extras.pop("_lines", [])
            append_memory(handoff)
            return {"handoffs": state["handoffs"] + [handoff],
                    "transcript": state["transcript"] + [f"## {name}"] + lines, **extras}
        return node

    def finish(state: OrchState) -> dict:
        if state["status"] != "running":
            return {}
        return {"status": "complete" if _done(state["handoffs"], pipeline[-1]) else "incomplete"}

    g = StateGraph(OrchState)
    g.add_node("supervisor", supervisor)
    for a in pipeline:
        g.add_node(a, make_node(a))
        g.add_edge(a, "supervisor")
    g.add_node("finish", finish)
    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route_after_supervisor,
                            {**{a: a for a in pipeline}, "FINISH": "finish", "retry": "supervisor"})
    g.add_edge("finish", END)
    return g.compile(checkpointer=checkpointer)


# ----------------------------------------------------------------------------------------------- specialists
class Ctx:
    """Everything the three specialists share."""

    def __init__(self, llm, sim_tools: list, ana_tools: list, *, label: str, p1_dir: Path, repo_root: Path,
                 approver=None, token_issuer=None, publish: bool = False, llms: dict | None = None,
                 pop_tools: list | None = None):
        self.llm, self.sim_tools, self.ana_tools = llm, sim_tools, ana_tools
        self.pop_tools = pop_tools or []                  # empty: the chain runs without the Générateur
        self.llms = llms or {}                   # optional model per agent (src/orchestration/models.py)
        self.label, self.p1_dir, self.repo_root = label, Path(p1_dir), Path(repo_root)
        self.approver, self.token_issuer, self.publish = approver, token_issuer, publish

    def llm_for(self, agent: str):
        return self.llms.get(agent, self.llm)


def _tool_json(messages, name: str, key: str, value) -> dict | None:
    for m in messages:
        if isinstance(m, ToolMessage) and m.name == name and m.status != "error":
            d = sim._json(m.content)
            if isinstance(d, dict) and d.get(key) == value:
                return d
    return None


def make_runners(ctx: Ctx) -> dict[str, Runner]:
    sim_by_name = {t.name: t for t in ctx.sim_tools}

    async def generateur(state: OrchState) -> tuple[dict, dict]:
        graph = gen.build_generateur_graph(ctx.llm_for("generateur"), ctx.pop_tools)
        task = ("Contrôle les microdonnées brutes de l'ENCDM 2014 et vérifie que population.csv peut être reconstruit à "
                "l'identique. Aperçu seulement : aucune écriture dans cette session.")
        final = await graph.ainvoke(gen.initial_state(task), {"recursion_limit": 40})
        lines = trace.agent_lines(final["messages"])
        found = gen.check_from_messages(final["messages"])
        pop_file = ctx.p1_dir / "data" / "processed" / "population.csv"
        sha = sha256(pop_file) if pop_file.exists() else None
        base = dict(population_variant="base", population_sha256=sha)
        if final["status"] != "complete":
            return make_handoff("generateur", "failed", note=f"contrôle incomplet : {final['status']}", **base), {"_lines": lines}
        stats = found.get("preview") or {}
        same = stats.get("identical_to_existing_population_csv")
        if same is not True:
            why = "population.csv absent" if same is None else "la reconstruction diffère du fichier existant"
            return make_handoff("generateur", "refused", note=f"population non vérifiée : {why}", **base), {"_lines": lines}
        note = (f"{stats.get('rows')} ménages, {stats.get('poor')} Pauvre, {stats.get('eligible')} éligibles : "
                "reconstruction identique à population.csv")
        return make_handoff("generateur", "ok", note=note, **base), {"_lines": lines}

    async def simulateur(state: OrchState) -> tuple[dict, dict]:
        graph = sim.build_simulateur_graph(ctx.llm_for("simulateur"), ctx.sim_tools)
        task = (f"Vérifie le run {ctx.label} du registre : appelle sim_list_runs puis sim_validate_output avec "
                f"label='{ctx.label}'. Ne lance aucun nouveau run. Réponds par un court résumé.")
        final = await graph.ainvoke(sim.initial_state(task), {"recursion_limit": 40})
        lines = trace.agent_lines(final["messages"])
        validated = _tool_json(final["messages"], "sim_validate_output", "label", ctx.label)
        entries = sim.parse_registry(await sim_by_name["sim_list_runs"].ainvoke({}))
        entry = next((e for e in entries if e.get("label") == ctx.label), None)
        if entry is None:
            return make_handoff("simulateur", "failed", run_label=ctx.label, note="run absent du registre"), {"_lines": lines}
        meta = json.loads((ctx.repo_root / entry["metadata_path"]).read_text(encoding="utf-8"))
        pop = meta.get("population") or {}
        common = dict(run_label=ctx.label, results_path=entry["results_path"], metadata_path=entry["metadata_path"],
                      population_variant=pop.get("variant"), population_sha256=pop.get("sha256"),
                      reportable=meta.get("reportable") is True)
        if not (validated and validated.get("passed") is True):
            return make_handoff("simulateur", "failed", note="sim_validate_output n'a pas validé le run", **common), {"_lines": lines}
        if not common["reportable"]:
            return make_handoff("simulateur", "refused", note="run non reportable : jamais une source de résultats",
                                **common), {"_lines": lines}
        checked = next((h for h in state["handoffs"] if h["from"] == "generateur" and h["status"] == "ok"), None)
        if checked and checked.get("population_sha256") and common["population_sha256"] != checked["population_sha256"]:
            return make_handoff("simulateur", "refused", note="le run n'a pas été joué sur la population vérifiée par le "
                                "Générateur (SHA-256 différents)", **common), {"_lines": lines}
        note = "run validé et reportable" + (", joué sur la population vérifiée par le Générateur" if checked else "")
        return make_handoff("simulateur", "ok", note=note, **common), {"entry": entry, "_lines": lines}

    async def analyste(state: OrchState) -> tuple[dict, dict]:
        sim_h = next(h for h in reversed(state["handoffs"]) if h["from"] == "simulateur" and h["status"] == "ok")
        try:
            staged = stage_run(state["entry"], ctx.p1_dir, ctx.repo_root)
        except StagingError as err:
            return make_handoff("analyste", "refused", run_label=ctx.label, note=f"staging refusé : {err}"), {}
        graph = ana.build_analyste_graph(ctx.llm_for("analyste"), ctx.ana_tools, staged, approver=ctx.approver,
                                         token_issuer=ctx.token_issuer)
        task = (f"Analyse le run {staged.label} (population : {staged.population_variant}). Fichiers déjà préparés par le "
                "système ; les arguments sont fixés. Appelle les outils d'analyse dans l'ordre attendu."
                + (" Publie ensuite l'export avec ana_publish_metrics (confirmed=true)." if ctx.publish else ""))
        final = await graph.ainvoke(ana.initial_state(task), {"recursion_limit": 60})
        lines = trace.agent_lines(final["messages"])
        analysis = ana.analysis_from_messages(final["messages"])
        cm = analysis.get("compute_metrics") or {}
        base = dict(run_label=staged.label, results_path=staged.results_rel, metadata_path=staged.metadata_rel,
                    population_variant=staged.population_variant, population_sha256=staged.population_sha256,
                    reportable=sim_h["reportable"])
        if final["status"] != "complete":
            return make_handoff("analyste", "failed", note=f"analyse incomplète : {final['status']}", **base), {"_lines": lines}
        if (cm.get("run_status") or {}).get("status") != "reportable":
            return make_handoff("analyste", "refused", note="statut du run non reportable côté analyse", **base), {"_lines": lines}
        note = f"base personne : {cm.get('person_basis')}" + ("; export publié" if analysis.get("publish") else "")
        extras = {"analysis": {**analysis, "run_label": staged.label}, "staged": staged.__dict__, "_lines": lines}
        return make_handoff("analyste", "ok", note=note, **base), extras

    async def redacteur(state: OrchState) -> tuple[dict, dict]:
        label = ctx.label
        cm = {**(state["analysis"].get("compute_metrics") or {}), "run_label": label}
        call_id = "orch_analysis_1"
        history = [AIMessage(content="", tool_calls=[{"name": "ana_compute_metrics", "args": {}, "id": call_id,
                                                      "type": "tool_call"}]),
                   ToolMessage(content=json.dumps(cm, ensure_ascii=False), tool_call_id=call_id,
                               name="ana_compute_metrics")]
        keys = sorted(k for k in build_facts(history) if k.startswith(("impact.", "analysis.")))
        variant = state["handoffs"][-1].get("population_variant")
        task = (f"Rédige le rapport sur le run {label} (population : {variant}). Les indicateurs d'impact viennent de "
                "l'Analyste et sont déjà fournis : n'essaie pas de les relire par un outil. Clés disponibles, à "
                "utiliser comme {{clé:format}} (taux et écarts en fraction : format pct2 ou f4) : " + ", ".join(keys)
                + f". Appelle sim_get_budget_account (label='{label}', run_id='R1', scenario_id='S3') pour citer "
                "l'utilisation du budget. Décris la pauvreté, l'écart de pauvreté et le Gini par scénario, la part du "
                "budget utilisée par S3, et rappelle que ces résultats sont conditionnels aux hypothèses, sans "
                "causalité ni prévision.")
        graph = red.build_redacteur_graph(ctx.llm_for("redacteur"), ctx.sim_tools)
        init = red.initial_state(task)
        init["messages"] = init["messages"] + history
        final = await graph.ainvoke(init, {"recursion_limit": 60})
        lines = trace.agent_lines(final["messages"][len(init["messages"]):])
        base = dict(run_label=label, population_variant=variant, reportable=True)
        if final["status"] != "complete":
            return make_handoff("redacteur", "failed", note=f"rapport refusé : {final['status']} "
                                f"{final.get('problems', [])[:2]}", **base), {"_lines": lines}
        return make_handoff("redacteur", "ok", note="rapport rédigé, chiffres insérés par le code", **base), \
            {"report": final["report"], "_lines": lines}

    runners = {"simulateur": simulateur, "analyste": analyste, "redacteur": redacteur}
    if ctx.pop_tools:
        runners = {"generateur": generateur, **runners}
    return runners


def default_memory_text() -> str:
    return summarize_memory()
