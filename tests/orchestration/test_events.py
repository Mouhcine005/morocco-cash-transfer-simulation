import json

from src.orchestration.events import EventSink


def test_event_sink_appends_ordered_jsonl_with_utc_fields(tmp_path):
    sink = EventSink("run_0005", tmp_path, session_id="session-test")
    sink.emit("session_start", mode="scripted_demo", run_label="run_0005")
    sink.emit("session_end", status="complete")

    rows = [json.loads(line) for line in sink.path.read_text(encoding="utf-8").splitlines()]
    assert [row["seq"] for row in rows] == [1, 2]
    assert [row["event"] for row in rows] == ["session_start", "session_end"]
    assert all(row["session_id"] == "session-test" and row["ts"].endswith("Z") for row in rows)


def test_tool_argument_journal_redacts_person1_confirmation_token(tmp_path):
    sink = EventSink("run_0005", tmp_path, session_id="approval-session")
    sink.on_tool_start({"name": "ana_publish_metrics"}, '{"confirmation_token":"sensitive-token"}',
                       run_id="tool-1", metadata={"langgraph_node": "analyste"})
    journal = sink.path.read_text(encoding="utf-8")
    assert "sensitive-token" not in journal
    assert "[REDACTED]" in journal
