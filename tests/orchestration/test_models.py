import os

from src.orchestration import models


def test_each_agent_gets_its_model_and_default_is_the_fallback(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "base-model")
    monkeypatch.setenv("GEMINI_MODEL_SUPERVISOR", "sup-model")
    monkeypatch.delenv("GEMINI_MODEL_ANALYSTE", raising=False)
    names = models.model_names()
    assert names["supervisor"] == "sup-model" and names["analyste"] == "base-model"


def test_factory_sees_the_right_model_once_per_distinct_model_and_env_is_restored(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "base-model")
    monkeypatch.setenv("GEMINI_MODEL_SUPERVISOR", "sup-model")
    monkeypatch.setenv("GEMINI_MODEL_REDACTEUR", "sup-model")           # same bucket as the supervisor: one object
    for a in ("SIMULATEUR", "ANALYSTE"):
        monkeypatch.delenv(f"GEMINI_MODEL_{a}", raising=False)
    built = []

    def factory():
        built.append(os.environ["GEMINI_MODEL"])
        return object()

    llms = models.make_agent_llms(factory)
    assert sorted(built) == ["base-model", "sup-model"]                    # simulateur/analyste share base-model
    assert llms["supervisor"] is llms["redacteur"] and llms["simulateur"] is llms["analyste"]
    assert llms["supervisor"] is not llms["simulateur"]
    assert os.environ["GEMINI_MODEL"] == "base-model"                      # restored after each construction
