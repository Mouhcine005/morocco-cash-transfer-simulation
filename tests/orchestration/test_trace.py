import json

from langchain_core.messages import AIMessage, ToolMessage

from src.orchestration import trace


def tm(name, payload, status=None):
    return ToolMessage(content=payload if isinstance(payload, str) else json.dumps(payload), tool_call_id="x", name=name,
                       **({"status": status} if status else {}))


def test_calls_results_and_final_answer_are_listed_in_order():
    msgs = [AIMessage(content="", tool_calls=[{"name": "sim_validate_output", "args": {"label": "run_0005"}, "id": "1", "type": "tool_call"}]),
            tm("sim_validate_output", {"passed": True, "label": "run_0005"}),
            AIMessage(content="Le run est validé.")]
    lines = trace.agent_lines(msgs)
    assert lines[0] == "  → appelle sim_validate_output(label=run_0005)"
    assert "✓ validation du run : True" in lines[1] and lines[2].startswith("  ✎ Le run est validé")


def test_mcp_content_blocks_are_read_as_text():
    blocks = [{"type": "text", "text": json.dumps({"passed": False})}]
    assert "✗ validation du run : False" in trace.agent_lines([ToolMessage(content=blocks, tool_call_id="x", name="sim_validate_output")])[0]


def test_special_summaries_and_errors():
    cm = {"ok": True, "person_basis": "coef_indiv", "summary_by_scenario": {"S0": {}, "S1": {}, "S2": {}, "S3": {}, "baseline": {}}}
    assert "indicateurs de 4 scénarios, base personne : coef_indiv" in trace.agent_lines([tm("ana_compute_metrics", cm)])[0]
    pre = {"status": "needs_human_confirmation", "preview": {"identical_to_existing_population_csv": True}}
    assert "identique au fichier existant : True (rien écrit)" in trace.agent_lines([tm("pop_build_population", pre)])[0]
    assert trace.agent_lines([tm("ana_check_simulation", "ERREUR TECHNIQUE : boom", status="error")])[0].startswith("  ← ana_check_simulation : ✗")
    acct = {"label": "run_1", "run_id": "R1", "scenario_id": "S3", "budget_account": {"budget_utilization": 0.4882}}
    assert "utilisation du budget 0.4882" in trace.agent_lines([tm("sim_get_budget_account", acct)])[0]


def test_long_values_are_shortened():
    assert len(trace.short("x" * 500)) == 100 and trace.short("a  b\n c") == "a b c"
