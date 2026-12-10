import json

from api.routers import project


def test_bundled_report_and_memory_are_read_only_fallbacks(tmp_path, monkeypatch):
    fixture_dir = tmp_path / "web" / "fixtures"
    fixture_dir.mkdir(parents=True)
    (fixture_dir / "report_run_0005.md").write_text("Recorded report", encoding="utf-8")
    (fixture_dir / "memory_sample.jsonl").write_text(
        json.dumps({"from": "simulateur", "status": "ok", "run_label": "run_0005"}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(project, "ROOT", tmp_path)

    reports = project.list_reports()["reports"]
    assert reports[0]["label"] == "run_0005-demo"
    assert project.get_report("run_0005-demo")["content"] == "Recorded report"
    handoffs = project.handoffs(50)
    assert handoffs["partial"] is True
    assert handoffs["rows"][0]["from"] == "simulateur"
