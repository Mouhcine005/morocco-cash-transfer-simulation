import json

from langchain_core.messages import ToolMessage

from src.agents.grounding import build_facts, check_report, render_report

CM = {"ok": True, "person_basis": "coef_indiv", "run_status": {"status": "reportable"},
      "summary_by_scenario": {"S0": {"poverty_headcount": 0.05028, "gini": 0.3955},
                              "S1": {"poverty_headcount": 0.03652}}, "run_label": "run_0005"}


def msgs(cm=CM):
    return [ToolMessage(content=json.dumps(cm), tool_call_id="x", name="ana_compute_metrics")]


def test_impact_facts_come_from_the_analysis_message():
    f = build_facts(msgs())
    assert f["impact.run_0005.S0.poverty_headcount"] == 0.05028
    assert f["analysis.run_0005.person_basis"] == "coef_indiv" and f["meta.run_0005.reportable"] == "true"


def test_report_with_impact_placeholders_is_grounded_and_has_no_dev_banner():
    f = build_facts(msgs())
    text = ("En S0, le taux de pauvreté est {{impact.run_0005.S0.poverty_headcount:pct2}} ; en S1 "
            "{{impact.run_0005.S1.poverty_headcount:pct2}}. Base : {{analysis.run_0005.person_basis}}.")
    assert check_report(text, f) == []
    out = render_report(text, f)
    assert "5.03%" in out and "3.65%" in out and "coef_indiv" in out and "DÉVELOPPEMENT" not in out


def test_bare_numbers_and_unknown_impact_keys_are_still_refused():
    f = build_facts(msgs())
    assert check_report("La pauvreté est de 5%.", f)
    assert check_report("{{impact.run_0005.S9.poverty_headcount:pct2}}", f)


def test_message_without_run_label_is_ignored():
    cm = {k: v for k, v in CM.items() if k != "run_label"}
    assert build_facts(msgs(cm)) == {}
