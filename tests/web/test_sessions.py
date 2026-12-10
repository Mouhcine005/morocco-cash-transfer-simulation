import json
import threading
import time

from api.services.session_manager import SessionManager

from api.services.sessions import get_session, list_sessions


def test_recorded_events_are_listed_and_corrupt_jsonl_lines_are_skipped(tmp_path):
    folder = tmp_path / "outputs" / "orchestration" / "run_0005"
    folder.mkdir(parents=True)
    events = folder / "events_20261209T120000Z.jsonl"
    events.write_text(
        json.dumps({"seq": 1, "session_id": "demo-1", "event": "session_start", "run_label": "run_0005", "mode": "scripted_demo"})
        + "\n{corrupt\n"
        + json.dumps({"seq": 2, "session_id": "demo-1", "event": "session_end", "status": "complete"})
        + "\n",
        encoding="utf-8",
    )

    sessions = list_sessions(tmp_path)
    assert sessions[0]["id"] == "demo-1"
    assert sessions[0]["status"] == "complete"
    assert sessions[0]["corrupt_lines"] == 1
    assert len(get_session(tmp_path, "demo-1")["events"]) == 2


def test_legacy_markdown_session_is_marked_partial(tmp_path):
    folder = tmp_path / "outputs" / "orchestration" / "run_0005"
    folder.mkdir(parents=True)
    (folder / "session_20261209T120000Z.md").write_text("# Recorded session", encoding="utf-8")

    row = list_sessions(tmp_path)[0]
    assert row["journal_partiel"] is True
    assert row["status"] == "journal partiel"
    assert get_session(tmp_path, row["id"])["log"] == "# Recorded session"


def test_bundled_demo_fixture_is_available_without_outputs(tmp_path):
    fixture_dir = tmp_path / "web" / "fixtures"
    fixture_dir.mkdir(parents=True)
    fixture = "# Session d'orchestration\n\n## Statut final : complete\n"
    (fixture_dir / "scripted_demo_session.md").write_text(fixture, encoding="utf-8")

    row = next(item for item in list_sessions(tmp_path) if item["id"] == "fixture:scripted_demo")
    assert row["journal_partiel"] is True
    assert row["recorded_status"] == "complete"
    detail = get_session(tmp_path, row["id"])
    assert detail["log"] == fixture
    assert detail["events"][-1]["event"] == "session_end"


def test_approval_decision_is_bound_to_a_pending_request_and_default_deny(tmp_path):
    manager = SessionManager(tmp_path)
    approval_dir = tmp_path / "outputs" / "approvals" / "session"
    approval_dir.mkdir(parents=True)
    approval_id = "approval-1"
    (approval_dir / f"{approval_id}.request.json").write_text(
        json.dumps({"approval_id": approval_id}), encoding="utf-8")
    manager._sessions["session"] = {"id": "session", "mode": "live", "run_label": "run_0005",
        "status": "running", "started": time.time(), "events": [], "approval_dir": approval_dir,
        "event_file": approval_dir / "events.jsonl", "process": None, "publish": True}

    assert manager.decide("session", approval_id, "deny") is True
    assert json.loads((approval_dir / f"{approval_id}.response.json").read_text(encoding="utf-8"))["decision"] == "deny"
    assert manager.decide("session", approval_id, "approve") is False
