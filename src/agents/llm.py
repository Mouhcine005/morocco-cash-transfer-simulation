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
    from langchain_google_genai import ChatGoogleGenerativeAI
    return ChatGoogleGenerativeAI(model=model, api_key=key, temperature=0)
