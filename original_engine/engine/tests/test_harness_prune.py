"""Harness tests: disk hygiene (old-version checkpoint pruning keeps receipts/logs, skips locked runs, stays under root)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))
import synthetic_env as se  # noqa: E402,F401  (puts harness on sys.path)
from shb_prune import prune_old_versions  # noqa: E402


def _run_dir(root: Path, run_id: str, locked: bool = False) -> Path:
    run = root / "attempts" / "m" / "w" / run_id
    (run / "checkpoints" / "rows").mkdir(parents=True)
    (run / "checkpoints" / "rows" / "rows-000000.jsonl").write_bytes(b"x" * 1000)
    (run / "FAILURE_RECEIPT_001.json").write_text("{}", encoding="utf-8")
    (run / "logs.txt").write_text("log", encoding="utf-8")
    if locked:
        (run / "RUN_LOCK.json").write_text(json.dumps({"pid": 1}), encoding="utf-8")
    return run


def test_harness_prune_keeps_last_two_versions_and_receipts(tmp_path):
    root = tmp_path / "S"
    cfg = {"root": str(root)}
    runs = {v: _run_dir(root, f"prod-v{v:03d}") for v in (1, 2, 3)}
    locked_old = _run_dir(root, "pilot-a-v000", locked=True)
    removed = prune_old_versions(cfg, "m", "w")
    assert removed == 1000
    assert not (runs[1] / "checkpoints").exists()
    assert (runs[1] / "FAILURE_RECEIPT_001.json").is_file() and (runs[1] / "logs.txt").is_file()
    assert (runs[1] / "CHECKPOINTS_PRUNED.json").is_file()
    assert (runs[2] / "checkpoints").is_dir() and (runs[3] / "checkpoints").is_dir()
    assert (locked_old / "checkpoints").is_dir()  # a possibly-live run is never touched


def test_harness_prune_clears_readonly_attribute(tmp_path):
    """Regression (2026-12-08): read-only checkpoint dirs (left by an older run) must not fail acceptance."""
    import os
    import stat
    from shb_prune import prune_accepted_cell

    root = tmp_path / "S"
    cfg = {"root": str(root)}
    run = _run_dir(root, "pilot-a-v001")
    os.chmod(run / "checkpoints" / "rows" / "rows-000000.jsonl", stat.S_IREAD)
    os.chmod(run / "checkpoints" / "rows", stat.S_IREAD | stat.S_IEXEC)
    assert prune_accepted_cell(cfg, "m", "w") == 1000
    assert not (run / "checkpoints").exists() and (run / "CHECKPOINTS_PRUNED.json").is_file()


def test_harness_prune_failure_is_recorded_not_raised(tmp_path, monkeypatch):
    import shb_prune

    root = tmp_path / "S"
    cfg = {"root": str(root)}
    run = _run_dir(root, "pilot-a-v001")

    def boom(*a, **k):
        raise PermissionError("locked")

    monkeypatch.setattr(shb_prune.shutil, "rmtree", boom)
    assert shb_prune.prune_accepted_cell(cfg, "m", "w") == 0
    assert (run / "checkpoints").is_dir()
    assert list(run.glob("CHECKPOINT_PRUNE_FAILED_*.json"))
