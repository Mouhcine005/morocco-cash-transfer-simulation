"""SCRIPTED demo of the whole chain: NO LANGUAGE MODEL IS CALLED.

A scripted model replays prepared choices (one per agent) so that the complete plumbing can be seen end to end without a
key, a quota or a network: the four agents, the real MCP servers of both projects, the guardrails, the hand-offs, the
number grounding. It deliberately includes ONE wrong supervisor choice to show the guardrail refusing it.
It proves the wiring. It says nothing about how well Gemini chooses: for that, run without --scripted-demo.
"""
from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, ChatResult

BANNER = ("⚠ MODÈLE SCRIPTÉ : aucun LLM n'est appelé. Les choix ci-dessous sont rejoués, pas décidés par un modèle ; "
          "la démo montre le câblage (agents, serveurs MCP, garde-fous, messages), pas la qualité des choix de Gemini.")


class ScriptedChatModel(BaseChatModel):
    script: list
    position: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted-demo"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        if self.position >= len(self.script):
            raise RuntimeError("scripted demo: the agent asked for more model turns than scripted")
        msg = self.script[self.position]
        self.position += 1
        return ChatResult(generations=[ChatGeneration(message=msg)])


def call(name: str, args: dict, call_id: str) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id, "type": "tool_call"}])


def say(text: str) -> AIMessage:
    return AIMessage(content=text)


def route(choice: str, reason: str, n: list = [0]) -> AIMessage:
    n[0] += 1
    return call("Route", {"next": choice, "reason": reason}, f"route{n[0]}")


def draft(label: str) -> str:
    l = label
    return (f"Rapport sur le run {l}. Pauvreté (base personne : {{{{analysis.{l}.person_basis}}}}) : S0 "
            f"{{{{impact.{l}.S0.poverty_headcount:pct2}}}}, S1 {{{{impact.{l}.S1.poverty_headcount:pct2}}}}, S2 "
            f"{{{{impact.{l}.S2.poverty_headcount:pct2}}}}, S3 {{{{impact.{l}.S3.poverty_headcount:pct2}}}}. Écart de "
            f"pauvreté : S0 {{{{impact.{l}.S0.poverty_gap:f4}}}}, S3 {{{{impact.{l}.S3.poverty_gap:f4}}}}. S3 utilise "
            f"{{{{budget.{l}.R1.S3.budget_utilization:pct1}}}} du budget. Résultats conditionnels aux hypothèses, sans "
            "causalité ni prévision.")


def demo_llms(label: str, with_generateur: bool = True, publish: bool = False) -> dict:
    sup = []
    if with_generateur:
        sup += [route("analyste", "Les indicateurs sont l'objectif final : je commence par l'analyse."),   # wrong on purpose
                route("generateur", "Avant tout, il faut s'assurer que la population est fiable.")]
    sup += [route("simulateur", "La population est vérifiée : je contrôle le run de simulation à analyser."),
            route("analyste", "Le run est validé et reportable : on peut calculer les indicateurs."),
            route("redacteur", "L'analyse est terminée : on peut rédiger le rapport."),
            route("FINISH", "Le rapport est rédigé et chaque agent a terminé.")]
    ana = [call("ana_check_population", {}, "a1"), call("ana_check_simulation", {}, "a2"),
           call("ana_read_run_metadata", {}, "a3"), call("ana_compute_metrics", {}, "a4")]
    if publish:
        ana.append(call("ana_publish_metrics", {"confirmed": True}, "a5"))
    return {
        "supervisor": ScriptedChatModel(script=sup),
        "generateur": ScriptedChatModel(script=[
            call("pop_list_raw_files", {}, "g1"), call("pop_inspect_data", {}, "g2"), call("pop_compare_rgph", {}, "g3"),
            call("pop_build_population", {"confirmed": False}, "g4"),
            say("Données brutes présentes et inspectées ; le RGPH est absent du dépôt (comparaison impossible) ; "
                "la reconstruction de la population est identique au fichier existant.")]),
        "simulateur": ScriptedChatModel(script=[call("sim_validate_output", {"label": label}, "s1"),
                                                say("Le run est enregistré, validé et reportable.")]),
        "analyste": ScriptedChatModel(script=ana + [say("Population et simulation vérifiées, métadonnées cohérentes, "
                                                        "indicateurs calculés.")]),
        "redacteur": ScriptedChatModel(script=[
            call("sim_get_budget_account", {"label": label, "scenario_id": "S3", "run_id": "R1"}, "r1"),
            say(draft(label))]),
    }
