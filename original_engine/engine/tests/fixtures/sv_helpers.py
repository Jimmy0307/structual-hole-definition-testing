"""TEST-ONLY helpers to drive the real supervisor process against a synthetic environment."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

import synthetic_env as se


def start_background(env: dict[str, Any], *args: str, extra_env: dict[str, str] | None = None) -> subprocess.Popen:
    cmd = [se.PYTHON, "-B", str(se.SUPERVISOR / "supervisor.py"), "--config", str(env["config"]), *args]
    log = open(Path(env["tmp"]) / f"supervisor_{time.time_ns()}.log", "wb")  # noqa: SIM115  closed by the OS at exit
    return subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=se.child_env(env, **(extra_env or {})),
                            cwd=str(env["tmp"]))


def run_until_idle(env: dict[str, Any], *args: str, extra_env: dict[str, str] | None = None, timeout: float = 300) -> int:
    proc = start_background(env, "--exit-when-idle", *args, extra_env=extra_env)
    return proc.wait(timeout=timeout)


def wait_for(predicate: Callable[[], Any], timeout: float = 60, interval: float = 0.1) -> Any:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            value = predicate()
        except (OSError, ValueError, KeyError, sqlite3.Error):
            value = None
        if value:
            return value
        time.sleep(interval)
    raise AssertionError(f"condition not met within {timeout}s")


def jobs(env: dict[str, Any]) -> dict[str, dict[str, Any]]:
    db = sqlite3.connect(f"file:{(Path(env['root']) / 'state' / 'queue.sqlite').as_posix()}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        return {r["job_id"]: dict(r) for r in db.execute("SELECT * FROM jobs")}
    finally:
        db.close()


def heartbeat(env: dict[str, Any]) -> dict[str, Any]:
    return json.loads((Path(env["root"]) / "state" / "heartbeat.json").read_text(encoding="utf-8"))


def log_events(env: dict[str, Any]) -> list[dict[str, Any]]:
    path = Path(env["root"]) / "logs" / "supervisor.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def accepted(env: dict[str, Any]) -> list[Path]:
    return sorted((Path(env["root"]) / "accepted").glob("*/*/ACCEPTED_PRODUCTION_RESULT.json"))
