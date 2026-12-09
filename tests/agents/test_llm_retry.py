"""The Gemini adapter: stalls and 503 are retried a limited number of times, a 429 is never retried.
The provider call is replaced by a fake: no network, no key, no quota used."""
import asyncio

import pytest

pytest.importorskip("langchain_google_genai")

from langchain_google_genai import ChatGoogleGenerativeAI  # noqa: E402
from langchain_google_genai.chat_models import GoogleAPIError  # noqa: E402

from src.agents import llm as llm_mod  # noqa: E402


def api_error(message: str) -> Exception:
    """A GoogleAPIError carrying `message`, whatever the constructor of the installed library version expects."""
    try:
        err = GoogleAPIError(message)
    except TypeError:
        err = GoogleAPIError.__new__(GoogleAPIError)
        Exception.__init__(err, message)
    assert message in str(err)
    return err


def make(monkeypatch, fake, *, attempts=3, timeout=90.0):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-test")
    monkeypatch.setattr(ChatGoogleGenerativeAI, "_agenerate", fake)
    monkeypatch.setattr(llm_mod, "ATTEMPTS", attempts)
    monkeypatch.setattr(llm_mod, "TIMEOUT_S", timeout)
    monkeypatch.setattr(llm_mod, "FIRST_WAIT_S", 0.0)
    return llm_mod.make_llm()


def test_a_503_is_retried_and_the_second_answer_is_used(monkeypatch):
    calls = []

    async def fake(self, *a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise api_error("503 UNAVAILABLE: high demand")
        return "ANSWER"

    assert asyncio.run(make(monkeypatch, fake)._agenerate([])) == "ANSWER"
    assert len(calls) == 2


def test_a_permanent_503_stops_after_exactly_the_configured_attempts(monkeypatch):
    calls = []

    async def fake(self, *a, **k):
        calls.append(1)
        raise api_error("503 UNAVAILABLE")

    with pytest.raises(RuntimeError, match="indisponible après 3 essais"):
        asyncio.run(make(monkeypatch, fake, attempts=3)._agenerate([]))
    assert len(calls) == 3


def test_a_silent_hang_hits_the_time_limit_and_is_retried(monkeypatch):
    calls = []

    async def fake(self, *a, **k):
        calls.append(1)
        await asyncio.sleep(30)

    with pytest.raises(RuntimeError, match="aucune réponse"):
        asyncio.run(make(monkeypatch, fake, attempts=2, timeout=0.05)._agenerate([]))
    assert len(calls) == 2


def test_a_429_quota_error_is_never_retried(monkeypatch):
    calls = []

    async def fake(self, *a, **k):
        calls.append(1)
        raise api_error("429 RESOURCE_EXHAUSTED: quota")

    with pytest.raises(GoogleAPIError, match="429"):
        asyncio.run(make(monkeypatch, fake)._agenerate([]))
    assert len(calls) == 1
