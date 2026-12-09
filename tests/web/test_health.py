from api import main


def test_health_exposes_safe_runtime_status(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-secret-value")
    payload = main.health()

    assert payload["status"] == "ok"
    assert payload["key_present"] is True
    assert "/api/health" in main.app.openapi()["paths"]
    assert set(payload["models"]) == {"supervisor", "simulateur", "analyste", "redacteur"}
    assert all(isinstance(value, bool) for value in payload["data_availability"].values())
    assert "test-secret-value" not in str(payload)


def test_health_reports_missing_key_without_echoing_environment(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "ROOT", tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    payload = main.health()

    assert payload["key_present"] is False
    assert not any(payload["data_availability"].values())
    assert "GEMINI_API_KEY" not in str(payload)
