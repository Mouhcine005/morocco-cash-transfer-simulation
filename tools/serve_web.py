"""Run the local web API and, optionally, the Vite development server."""
from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _stop(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        process.send_signal(signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=2)


def _wait_for_api(process: subprocess.Popen, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("L'API web s'est arrêtée avant de démarrer.")
        try:
            with urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=1):
                return
        except (OSError, urllib.error.URLError):
            time.sleep(0.2)
    raise RuntimeError("L'API web n'a pas répondu dans le délai prévu.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", action="store_true", help="Lance aussi Vite avec rechargement à chaud.")
    args = parser.parse_args()

    api = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "api.main:app", "--host", "127.0.0.1", "--port", "8000"],
        cwd=ROOT,
    )
    vite: subprocess.Popen | None = None
    try:
        _wait_for_api(api)
        if args.dev:
            npm = "npm.cmd" if os.name == "nt" else "npm"
            vite = subprocess.Popen(
                [npm, "run", "dev", "--", "--host", "127.0.0.1"],
                cwd=ROOT / "web",
            )
            print("Interface : http://127.0.0.1:5173  (API : http://127.0.0.1:8000)", flush=True)
        else:
            print("Interface : http://127.0.0.1:8000", flush=True)
        while api.poll() is None and (vite is None or vite.poll() is None):
            time.sleep(0.25)
        return api.returncode or (vite.returncode if vite else 0) or 0
    except KeyboardInterrupt:
        return 0
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        _stop(vite)
        _stop(api)


if __name__ == "__main__":
    raise SystemExit(main())
