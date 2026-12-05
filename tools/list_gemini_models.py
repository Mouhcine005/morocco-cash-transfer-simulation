"""List the Gemini models your key can use for generateContent (names change often, so none is hard-coded).

Usage (repo root, venv active, key in .env or in the session):
    python tools/list_gemini_models.py
Copy ONE printed name into GEMINI_MODEL in .env. The key itself is never printed.
"""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")
key = os.environ.get("GEMINI_API_KEY")
print("key present:", "yes" if key else "no")
if not key:
    raise SystemExit("GEMINI_API_KEY is missing: fill .env (copy .env.example) or set it in the session")

from google import genai  # noqa: E402

try:
    client = genai.Client(api_key=key)
    names = []
    for m in client.models.list():
        actions = getattr(m, "supported_actions", None) or []
        if "generateContent" in actions:
            names.append(m.name.removeprefix("models/"))
except Exception as err:   # wrong key, no network, quota...: show the type and message, never the key
    raise SystemExit(f"Could not list models: {type(err).__name__}: {err}")
print(f"{len(names)} model(s) support generateContent:")
for n in sorted(names):
    print(" ", n)
sys.exit(0)
