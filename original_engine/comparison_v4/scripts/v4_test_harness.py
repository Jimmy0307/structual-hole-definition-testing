"""Deterministic stdlib test harness with a hash-bound receipt."""
from __future__ import annotations

import hashlib
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

from v4_pipeline import V4, write_json

sys.path.insert(0, str(V4))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    tests_root = V4 / "tests"
    suite = unittest.defaultTestLoader.discover(str(tests_root), pattern="test_*.py", top_level_dir=str(V4))
    log_path = V4 / "logs" / "v4_tests.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    code_paths = [
        Path(__file__), Path(__file__).with_name("v4_pipeline.py"), Path(__file__).with_name("v4_core.py"),
        Path(__file__).with_name("v4_runner.py"), V4 / "launch_v4.ps1", tests_root / "__init__.py",
        Path(__file__).with_name("v4_r2_recovery.py"),
        tests_root / "test_v4_core.py", tests_root / "test_v4_pipeline_state.py",
        tests_root / "test_v4_r2_recovery.py",
    ]
    receipt = {
        "schema": "shb-v4-test-receipt/1",
        "status": "PASS" if result.wasSuccessful() else "FAIL",
        "started_utc": started,
        "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tests_run": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "code_sha256": {str(path): sha256(path) for path in code_paths},
        "test_source_sha256": {str(path): sha256(path) for path in sorted(tests_root.glob("test_*.py"))},
        "log_path": str(log_path),
        "log_sha256": sha256(log_path),
        "synthetic_only": True,
        "production_data_used": False,
    }
    write_json(V4 / "V4_TEST_RECEIPT.json", receipt)
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
