import pytest

from src.agents.llm import LLMConfigError, make_llm


def test_missing_key_or_model_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "some-model")
    with pytest.raises(LLMConfigError, match="GEMINI_API_KEY"):
        make_llm()
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.delenv("GEMINI_MODEL")
    with pytest.raises(LLMConfigError, match="GEMINI_MODEL"):
        make_llm()


def test_model_object_is_built_from_env_without_network(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-key-for-test")
    monkeypatch.setenv("GEMINI_MODEL", "some-model")
    llm = make_llm()
    assert llm.model.endswith("some-model")
