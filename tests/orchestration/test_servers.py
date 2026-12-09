import os

from src.orchestration import servers


def test_model_key_is_never_passed_to_the_mcp_servers(monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "secret-value")
    monkeypatch.setenv("GOOGLE_API_KEY", "other-secret")
    monkeypatch.setenv("SOME_SETTING", "kept")
    conn = servers.connections(tmp_path)
    for name in ("sim", "ana"):
        assert "GEMINI_API_KEY" not in conn[name]["env"] and "GOOGLE_API_KEY" not in conn[name]["env"]
        assert conn[name]["env"]["SOME_SETTING"] == "kept"
    assert conn["ana"]["cwd"] == str(tmp_path) and conn["ana"]["args"] == ["-m", "src.agents.mcp_server"]
    assert conn["sim"]["cwd"] == str(servers.REPO_ROOT)


def test_population_server_is_added_only_when_asked(tmp_path):
    assert "pop" not in servers.connections(tmp_path)
    pop = servers.connections(tmp_path, with_pop=True)["pop"]
    assert pop["args"] == ["-m", "src.agents.mcp_population_server"] and pop["cwd"] == str(tmp_path)
    assert "GEMINI_API_KEY" not in pop["env"]
