"""Persistent job queue (SQLite, S\\state\\queue.sqlite) for the offline supervisor.

Job kinds: prepare, pilot_run_1, pilot_run_2, run, accept.
States:    PENDING, RUNNING, DONE, FAILED_RETRYABLE, BLOCKED.
Deterministic order: phase_rank (prepare 0, accept 1, pilot runs 2, production runs 3), est_seconds (cheap layers and
windows first), method/group, window, kind.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterable

PENDING, RUNNING, DONE, RETRY, BLOCKED = "PENDING", "RUNNING", "DONE", "FAILED_RETRYABLE", "BLOCKED"
STATES = (PENDING, RUNNING, DONE, RETRY, BLOCKED)
PHASE_RANK = {"prepare": 0, "accept": 1, "pilot_run_1": 2, "pilot_run_2": 2, "run": 3}

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    method_id TEXT NOT NULL DEFAULT '',
    window_id TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 0,
    manifest_path TEXT NOT NULL DEFAULT '',
    run_id TEXT NOT NULL DEFAULT '',
    depends_on TEXT NOT NULL DEFAULT '[]',
    phase_rank INTEGER NOT NULL,
    est_seconds REAL NOT NULL DEFAULT 0,
    est_rss_bytes INTEGER NOT NULL DEFAULT 0,
    wall_limit REAL NOT NULL,
    rss_limit INTEGER NOT NULL,
    state TEXT NOT NULL,
    launches INTEGER NOT NULL DEFAULT 0,
    transient_retries INTEGER NOT NULL DEFAULT 0,
    next_eligible REAL NOT NULL DEFAULT 0,
    pid INTEGER,
    pid_create_time REAL,
    cpu_slot INTEGER,
    started REAL,
    finished REAL,
    last_exit_code INTEGER,
    blocked_code TEXT,
    receipt_path TEXT,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_state ON jobs(state);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


class JobStore:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.db = sqlite3.connect(str(path), isolation_level=None, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # -- writes -------------------------------------------------------------------------------------------------
    def add(self, job: dict[str, Any]) -> bool:
        """Insert if absent (idempotent). Returns True if inserted."""
        now = time.time()
        row = {
            "kind": job["kind"], "method_id": job.get("method_id", ""), "window_id": job.get("window_id", ""),
            "version": int(job.get("version", 0)), "manifest_path": job.get("manifest_path", ""), "run_id": job.get("run_id", ""),
            "depends_on": json.dumps(job.get("depends_on", [])), "phase_rank": PHASE_RANK[job["kind"]],
            "est_seconds": float(job.get("est_seconds", 0)), "est_rss_bytes": int(job.get("est_rss_bytes", 0)),
            "wall_limit": float(job["wall_limit"]), "rss_limit": int(job["rss_limit"]), "state": job.get("state", PENDING),
            "blocked_code": job.get("blocked_code"), "created": now, "updated": now, "job_id": job["job_id"],
        }
        cols = ",".join(row)
        marks = ",".join("?" for _ in row)
        cur = self.db.execute(f"INSERT OR IGNORE INTO jobs ({cols}) VALUES ({marks})", tuple(row.values()))
        return cur.rowcount == 1

    def update(self, job_id: str, **fields: Any) -> None:
        fields["updated"] = time.time()
        sets = ",".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE jobs SET {sets} WHERE job_id=?", (*fields.values(), job_id))

    def set_meta(self, key: str, value: Any) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def get_meta(self, key: str, default: Any = None) -> Any:
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    # -- reads --------------------------------------------------------------------------------------------------
    def get(self, job_id: str) -> dict[str, Any] | None:
        row = self.db.execute("SELECT * FROM jobs WHERE job_id=?", (job_id,)).fetchone()
        return dict(row) if row else None

    def by_state(self, *states: str) -> list[dict[str, Any]]:
        marks = ",".join("?" for _ in states)
        return [dict(r) for r in self.db.execute(f"SELECT * FROM jobs WHERE state IN ({marks})", states)]

    def all(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.db.execute("SELECT * FROM jobs")]

    def runnable(self, now: float) -> list[dict[str, Any]]:
        """PENDING / due FAILED_RETRYABLE jobs whose dependencies are all DONE, in deterministic order."""
        rows = [dict(r) for r in self.db.execute(
            "SELECT * FROM jobs WHERE state=? OR (state=? AND next_eligible<=?) "
            "ORDER BY phase_rank, est_seconds, method_id, window_id, kind, job_id", (PENDING, RETRY, now))]
        done = {r["job_id"] for r in self.db.execute("SELECT job_id FROM jobs WHERE state=?", (DONE,))}
        return [r for r in rows if all(dep in done for dep in json.loads(r["depends_on"]))]

    def counts(self) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        for r in self.db.execute("SELECT kind, state, COUNT(*) AS n FROM jobs GROUP BY kind, state"):
            out.setdefault(r["kind"], {})[r["state"]] = r["n"]
        return out

    def state_counts(self) -> dict[str, int]:
        return {r["state"]: r["n"] for r in self.db.execute("SELECT state, COUNT(*) AS n FROM jobs GROUP BY state")}

    def propagate_blocked_dependencies(self) -> list[str]:
        """Jobs waiting on a BLOCKED dependency become BLOCKED (DEPENDENCY_BLOCKED). Returns affected ids."""
        blocked = {r["job_id"] for r in self.db.execute("SELECT job_id FROM jobs WHERE state=?", (BLOCKED,))}
        affected = []
        for r in self.by_state(PENDING, RETRY):
            deps = json.loads(r["depends_on"])
            bad = [d for d in deps if d in blocked]
            if bad:
                self.update(r["job_id"], state=BLOCKED, blocked_code=f"DEPENDENCY_BLOCKED:{bad[0]}")
                affected.append(r["job_id"])
        return affected

    def supersede(self, method_id: str, window_id: str, latest_version: int) -> list[str]:
        affected = []
        for r in self.by_state(PENDING, RETRY):
            if r["method_id"] == method_id and r["window_id"] == window_id and r["kind"] != "prepare" and r["version"] < latest_version:
                self.update(r["job_id"], state=BLOCKED, blocked_code=f"SUPERSEDED_BY_MANIFEST_V{latest_version:03d}")
                affected.append(r["job_id"])
        return affected

    def ids(self, rows: Iterable[dict[str, Any]]) -> list[str]:
        return [r["job_id"] for r in rows]
