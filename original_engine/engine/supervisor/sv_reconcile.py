"""Resume reconciliation (audit C1, researcher decision round 10 item 3).

On supervisor start, a job still RUNNING in the store belongs to a previous life (crash, power loss, kill). Before
it is resumed it is RECONCILED against the immutable results on disk; nothing is recomputed unconditionally:

  pilot_run_1 / pilot_run_2 / run
      EXECUTION_RECEIPT.json exists in attempts/<group>/<window>/<run_id>/ with status PASS_PLUGIN_CELL_EXECUTION,
      the job's run_id, the sha256 of the job's manifest file, and every output hash re-verifying
          -> RECONCILED_DONE (the job is marked DONE without a launch)
      receipt exists but any check fails  -> RECONCILE_FAILED:<reason>, resumed (cell_exec then refuses to overwrite
          the write-once receipt: IMMUTABLE_EXECUTION_RECEIPT_CONFLICT / OUTPUT_* -> BLOCKED, fail closed)
      no receipt                          -> NO_RECEIPT, resumed from its committed checkpoints
  accept
      the window's ACCEPTED_PRODUCTION_RESULT.json (or, for a pilot-only cell, its PILOT_ACCEPTANCE.json) exists and
      records exactly the job's manifest sha256 -> RECONCILED_DONE; otherwise resumed (accept is idempotent and
      write-once: it copies nothing over an existing result and never rewrites a record)

Every decision is returned with its reason so the supervisor logs it (RESUME_RECONCILED / RESUME_AFTER_RESTART).
Read-only: this module never writes.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import shb_cells as cells
from shb_io import GateFail, read_json, sha256_file, verify_records

RUN_KINDS = ("pilot_run_1", "pilot_run_2", "run")
RECONCILED_DONE = "RECONCILED_DONE"
EXEC_PASS = "PASS_PLUGIN_CELL_EXECUTION"


def _manifest_sha(job: dict[str, Any]) -> str | None:
    path = Path(str(job.get("manifest_path") or ""))
    try:
        return sha256_file(path) if path.is_file() else None
    except OSError:
        return None


def reconcile_run(root: Path, job: dict[str, Any]) -> tuple[str, str | None, str | None]:
    """(decision, reason, receipt_path) for a run-kind job; decision RECONCILED_DONE or RESUME."""
    if not job.get("run_id"):
        return "RESUME", "NO_RUN_ID", None
    receipt = cells.attempt_dir(root, job["method_id"], job["window_id"], job["run_id"]) / cells.EXEC_RECEIPT_NAME
    if not receipt.is_file():
        return "RESUME", "NO_RECEIPT", None
    try:
        record = read_json(receipt)
    except (OSError, ValueError) as exc:
        return "RESUME", f"RECONCILE_FAILED:RECEIPT_UNREADABLE:{type(exc).__name__}", str(receipt)
    manifest_sha = _manifest_sha(job)
    if record.get("status") != EXEC_PASS:
        return "RESUME", f"RECONCILE_FAILED:RECEIPT_STATUS:{record.get('status')}", str(receipt)
    if record.get("run_id") != job["run_id"]:
        return "RESUME", "RECONCILE_FAILED:RUN_ID_MISMATCH", str(receipt)
    if manifest_sha is None or record.get("manifest_sha256") != manifest_sha:
        return "RESUME", "RECONCILE_FAILED:MANIFEST_SHA256_MISMATCH", str(receipt)
    try:
        verify_records(record.get("output_hashes") or [], "OUTPUT")
        if not record.get("output_hashes"):
            raise GateFail("OUTPUT_HASHES_EMPTY")
    except (GateFail, OSError, KeyError) as exc:
        return "RESUME", f"RECONCILE_FAILED:{getattr(exc, 'code', type(exc).__name__)}", str(receipt)
    return RECONCILED_DONE, "RECEIPT_AND_OUTPUT_HASHES_VERIFIED", str(receipt)


def reconcile_accept(root: Path, job: dict[str, Any]) -> tuple[str, str | None, str | None]:
    manifest_sha = _manifest_sha(job)
    if manifest_sha is None:
        return "RESUME", "RECONCILE_FAILED:MANIFEST_MISSING", None
    candidates = [cells.accepted_cell_dir(root, job["method_id"], job["window_id"]) / cells.ACCEPTED_NAME]
    pilot_base = root / "accepted" / job["method_id"] / "_pilot"
    if pilot_base.is_dir():
        candidates += sorted(pilot_base.glob(f"{job['window_id']}-*/{cells.PILOT_ACCEPTED_NAME}"))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            if read_json(path).get("manifest_sha256") == manifest_sha:
                if path.name == cells.ACCEPTED_NAME or not _needs_production_record(job):
                    return RECONCILED_DONE, "ACCEPTED_RECORD_FOR_THIS_MANIFEST", str(path)
        except (OSError, ValueError):
            continue
    return "RESUME", "NO_ACCEPTED_RECORD_FOR_THIS_MANIFEST", None


def _needs_production_record(job: dict[str, Any]) -> bool:
    """True unless the job's manifest is a pilot-only cell (no queue row): those never get a production record."""
    try:
        manifest = read_json(job["manifest_path"])
    except (OSError, ValueError, KeyError):
        return True
    return manifest.get("cell_kind") != cells.KIND_PILOT or bool((manifest.get("queue_binding") or {}).get("queue_row_present"))


def reconcile(root: Path, job: dict[str, Any]) -> tuple[str, str | None, str | None]:
    if job.get("kind") in RUN_KINDS:
        return reconcile_run(root, job)
    if job.get("kind") == "accept":
        return reconcile_accept(root, job)
    return "RESUME", "NOT_A_CELL_JOB", None
