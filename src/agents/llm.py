"""Model adapter (Gemini). The ONLY place that knows which provider is used.

The key is read from GEMINI_API_KEY and the model name from GEMINI_MODEL (environment variables, never in
code: TP4/TP-MCP rule). Pick a model your key can use with the listing command from the TP; names change
often, so none is hard-coded here.
"""
from __future__ import annotations

import os


class LLMConfigError(RuntimeError):
    """Missing environment configuration for the language model."""


def make_llm():
    key = os.environ.get("GEMINI_API_KEY")
    model = os.environ.get("GEMINI_MODEL")
    if not key:
        raise LLMConfigError("GEMINI_API_KEY is not set (PowerShell: $env:GEMINI_API_KEY = '...')")
    if not model:
        raise LLMConfigError("GEMINI_MODEL is not set (PowerShell: $env:GEMINI_MODEL = 'model-name-from-your-key')")

    import asyncio
    from langchain_google_genai import ChatGoogleGenerativeAI
    from langchain_google_genai.chat_models import GoogleAPIError

    class RetryingGemini(ChatGoogleGenerativeAI):
        """Hard time limit per request, plus waiting retries on 503 and on silent hangs.
        Never retries 429 (quota): that needs a human decision."""

        async def _agenerate(self, *args, **kwargs):
            delay = 5.0
            for attempt in range(1, 3):
                try:
                    return await asyncio.wait_for(super()._agenerate(*args, **kwargs), timeout=90)
                except asyncio.TimeoutError:
                    problem = "aucune réponse en 90s"
                except GoogleAPIError as err:
                    if "503" not in str(err):
                        raise
                    problem = "503 surcharge"
                if attempt == 2:
                    raise RuntimeError(f"Gemini indisponible après 2 essais ({problem})")
                print(f"[llm] {problem}, nouvel essai dans {delay:.0f}s ({attempt}/1)", flush=True)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60.0)

    return RetryingGemini(model=model, api_key=key, temperature=0)