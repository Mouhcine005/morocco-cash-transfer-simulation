import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("manifest", Path(__file__).resolve().parents[1] / "tools" / "write_final_runs_manifest.py")
mf = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mf)


def write_run(folder: Path, tag: str | None, variant: str = "base", changed: dict | None = None) -> None:
    name = "simulation_results" + (f"_{tag}" if tag else "") + ".csv"
    (folder / name).write_text("a,b\n1,2\n", encoding="utf-8")
    meta = {"mode": "report", "reportable": True, "annual_budget_mad": 2743778411.86, "budget_basis": "weighted",
            "transfer_consumption_share": 0.75, "base_seed": 21, "n_months": 12, "scenarios": ["S0", "S1", "S2", "S3"],
            "n_replications": 3, "configs": {"shocks": {"monthly_probability": 0.1, "size_fraction_min": 0.05,
                                                         "size_fraction_max": 0.2},
                                            "scenarios": {"s2_formula": "size_proportional", "s3_mode": "gap_closure",
                                                          "s3_gap_multiple": 1.0}},
            "population": {"sha256": "ab" * 32, "variant": variant}, "output": {"simulation_results": f"outputs/final/{name}", "n_rows": 12}}
    if changed is not None:
        meta["extra"] = {"sensitivity": {"name": tag, "changed": changed}}
    (folder / f"run_metadata{'_' + tag if tag else ''}.json").write_text(json.dumps(meta), encoding="utf-8")


def test_manifest_lists_every_run_with_hashes_and_changes(tmp_path):
    write_run(tmp_path, None)
    write_run(tmp_path, "pauvre_seul", variant="pauvre_seul")
    write_run(tmp_path, "s3_grossup", changed={"s3_gap_multiple": 1.3333})
    text = mf.build_manifest(tmp_path, commit="abc1234")
    assert "commit du dépôt : `abc1234`" in text and "2,743,778,411.86 MAD" in text
    assert "| run principal |" in text and "| rejeu `pauvre_seul` |" in text
    assert "sensibilité `s3_grossup`" in text and "s3_gap_multiple = 1.3333" in text
    assert mf.sha256(tmp_path / "simulation_results.csv") in text


def test_main_writes_the_file_in_utf8_with_lf(tmp_path):
    write_run(tmp_path, None)
    out = tmp_path / "docs" / "final_runs.md"
    assert mf.main(["--final-dir", str(tmp_path), "--out", str(out)]) == 0
    raw = out.read_bytes()
    assert b"\r" not in raw and "Runs finaux".encode("utf-8") in raw


def test_empty_folder_is_an_error(tmp_path):
    import pytest
    with pytest.raises(SystemExit):
        mf.build_manifest(tmp_path)
