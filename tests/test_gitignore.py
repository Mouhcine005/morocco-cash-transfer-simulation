"""Files the orchestrator and Person 1's tools generate inside analyse_population/ must never be committed
(a staged copy of a run is hundreds of MB)."""
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(shutil.which("git") is None or not (ROOT / ".git").exists(), reason="needs git and a clone")
@pytest.mark.parametrize("path", ["analyse_population/outputs/orchestration/run_0005/simulation_results.csv",
                                  "analyse_population/outputs/inspection/report.md",
                                  "outputs/orchestration/run_0005/report.md", ".env"])
def test_generated_files_are_ignored(path):
    done = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
    assert done.returncode == 0, f"{path} is not git-ignored"
