import os, re
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[1] / ".env")
from google import genai

client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
candidates = ["gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-3.5-flash",
              "gemini-3.6-flash", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
for name in candidates:
    try:
        client.models.generate_content(model=name, contents="Reply with the word ok.")
        print(f"{name:28} OK")
    except Exception as e:
        msg = str(e)
        bucket = re.search(r"model: ([\w.\-]+)", msg)
        code = re.search(r"\b(429|503|404|400)\b", msg)
        print(f"{name:28} FAIL {code.group(1) if code else '?'}"
              f"{'  bucket=' + bucket.group(1) if bucket else ''}")