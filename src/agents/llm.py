"""Model adapter (Gemini). The ONLY place that knows which provider is used.

The key is read from GEMINI_API_KEY and the model name from GEMINI_MODEL (environment variables, never in
code: TP4/TP-MCP rule). Pick a model your key can use with the listing command from the TP; names change
often, so none is hard-coded here.

Robustness (the free tier stalls and returns 503 now and then):
  * every request has a hard time limit (TIMEOUT_S);
  * a request that gets no answer, or a 503 (model overloaded), is retried after a short wait, up to ATTEMPTS
    requests in total;
  * a 429 (daily quota) is NEVER retried: it needs a human decision (wait for the reset or change model).
"""
from __future__ import annotations

import asyncio
import os

ATTEMPTS = 3            # requests per call, the first one included (read at call time, so tests can change it)
TIMEOUT_S = 90.0        # seconds without an answer before a request is abandoned
FIRST_WAIT_S = 5.0      # wait before the first retry, doubled each time (60 s at most)


class LLMConfigError(RuntimeError):
    """Missing environment configuration for the language model."""


def make_llm():
    key = os.environ.get("GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL")
    if not key:
        raise LLMConfigError("GEMINI_API_KEY is not set (PowerShell: $env:GEMINI_API_KEY = '...')")
    if not model:
        raise LLMConfigError("GEMINI_MODEL is not set (PowerShell: $env:GEMINI_MODEL = 'model-name-from-your-key')")

    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_google_genai.chat_models import GoogleAPIError

    class RetryingGemini(ChatGoogleGenerativeAI):
        """Hard time limit per request, plus waiting retries on 503 and on silent hangs."""

        async def _agenerate(self, *args, **kwargs):
            delay = FIRST_WAIT_S
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    return await asyncio.wait_for(super()._agenerate(*args, **kwargs), timeout=TIMEOUT_S)
                except asyncio.TimeoutError:
                    problem = f"aucune réponse en {TIMEOUT_S:.0f}s"
                except GoogleAPIError as err:
                    if "503" not in str(err):
                        raise
                    problem = "503 surcharge"
                if attempt == ATTEMPTS:
                    raise RuntimeError(f"Gemini indisponible après {ATTEMPTS} essais ({problem})")
                print(f"[llm] {problem}, nouvel essai dans {delay:.0f}s ({attempt}/{ATTEMPTS - 1})", flush=True)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60.0)

    return RetryingGemini(model=model, api_key=key, temperature=0)
