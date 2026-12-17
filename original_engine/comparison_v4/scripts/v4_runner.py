"""Finite, single-instance Windows background runner for SHB V4."""
from __future__ import annotations

import argparse
import json
import msvcrt
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

from v4_pipeline import V4, init_contract, load_verified_preflight_manifest, run_full, write_json


STATUS_PATH = V4 / "RUNNER_STATUS.json"
PROGRESS_PATH = V4 / "RUNNER_PROGRESS.json"
LOCK_PATH = V4 / "state" / "v4_runner.lock"
LOG_PATH = V4 / "logs" / "v4_runner.jsonl"
TASK_DEFAULT = "SHB_V4_MeasurementDisagreement"
HEARTBEAT_SECONDS = 30


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _event(event: str, **fields: Any) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with LOG_PATH.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps({"at_utc": utc_now(), "event": event, **fields}, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _progress() -> dict[str, Any]:
    try:
        return json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _acquire_lock(lock_path: Path = LOCK_PATH) -> Any | None:
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    stream = lock_path.open("a+b")
    stream.seek(0, os.SEEK_END)
    if stream.tell() == 0:
        stream.write(b"\0")
        stream.flush()
        os.fsync(stream.fileno())
    stream.seek(0)
    try:
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        stream.close()
        return None
    return stream


def _release_lock(stream: Any) -> None:
    try:
        stream.seek(0)
        msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    finally:
        stream.close()


def _heartbeat(stop: threading.Event, state: dict[str, Any]) -> None:
    while not stop.wait(HEARTBEAT_SECONDS):
        write_json(STATUS_PATH, {**state, "heartbeat_utc": utc_now(), "progress": _progress()})


def _already_terminal(contract_sha: str) -> bool:
    try:
        previous = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if previous.get("state") not in {"COMPLETED", "COMPLETED_PARTIAL", "FAILED_TERMINAL"}:
        return False
    if previous.get("contract_sha256") != contract_sha:
        return False
    if previous.get("state") == "FAILED_TERMINAL":
        return True
    try:
        manifest = V4 / "V4_OUTPUT_MANIFEST.csv"
        pipeline = __import__("v4_pipeline")
        manifest_sha = pipeline.sha256(manifest)
        for row in pipeline.read_csv(manifest):
            target = V4 / row["path"]
            if not target.is_file() or target.stat().st_size != int(row["bytes"]) or pipeline.sha256(target) != row["sha256"]:
                return False
    except OSError:
        return False
    return previous.get("output_manifest_sha256") == manifest_sha


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--task-name", default=TASK_DEFAULT)
    args = parser.parse_args()
    lock = _acquire_lock()
    if lock is None:
        _event("DUPLICATE_REFUSED", pid=os.getpid())
        return 3

    stop = threading.Event()
    heartbeat_thread: threading.Thread | None = None
    exit_code = 1
    state: dict[str, Any] = {
        "schema": "shb-v4-runner-status/1", "state": "STARTING", "pid": os.getpid(),
        "task_name": args.task_name, "started_utc": utc_now(), "heartbeat_utc": utc_now(),
        "progress": {},
    }
    try:
        V4.mkdir(parents=True, exist_ok=True)
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        try:
            psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
            state["priority"] = "BELOW_NORMAL"
        except (psutil.Error, AttributeError) as exc:
            state["priority"] = f"NOT_SET:{type(exc).__name__}"
        contract = init_contract()
        contract_sha = __import__("v4_pipeline").sha256(V4 / "config" / "V4_ANALYSIS_CONTRACT.json")
        state["contract_sha256"] = contract_sha
        if _already_terminal(contract_sha):
            state.update({"state": "ALREADY_TERMINAL", "finished_utc": utc_now()})
            write_json(STATUS_PATH, state)
            _event("ALREADY_TERMINAL", pid=os.getpid(), contract_sha256=contract_sha)
            exit_code = 0
            return exit_code

        records, preflight = load_verified_preflight_manifest()
        pilot_path = V4 / "V4_PILOT_RECEIPT.json"
        pilot = json.loads(pilot_path.read_text(encoding="utf-8")) if pilot_path.is_file() else {}
        if preflight.get("status") != "PASS" or pilot.get("status") != "PASS":
            raise RuntimeError("Runner requires passing preflight and production pilot receipts")
        if pilot.get("input_manifest_sha256") != __import__("v4_pipeline").sha256(V4 / "V4_INPUT_MANIFEST.csv"):
            raise RuntimeError("Pilot input manifest hash does not match current preflight manifest")

        state.update({"state": "RUNNING", "phase": "HASH_BOUND_ANALYSIS", "heartbeat_utc": utc_now(),
                      "preflight_status": preflight.get("status"), "pilot_status": pilot.get("status"),
                      "accepted_rows": len([r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"])})
        write_json(STATUS_PATH, state)
        _event("RUN_STARTED", pid=os.getpid(), task_name=args.task_name, contract_sha256=contract_sha)
        heartbeat_thread = threading.Thread(target=_heartbeat, args=(stop, state), daemon=True)
        heartbeat_thread.start()

        result = run_full()
        resumable_resource_units = int(result.get("run", {}).get("resource_resume_available", 0))
        final_state = "PAUSED_RESOURCE" if resumable_resource_units > 0 else (
            "COMPLETED" if result.get("audit_status") == "PASS" else (
                "COMPLETED_PARTIAL" if result.get("audit_status") == "PARTIAL" else "FAILED_TERMINAL"))
        state.update({"state": final_state, "phase": "FINISHED", "heartbeat_utc": utc_now(),
                      "finished_utc": utc_now(), "result": result,
                      "resume_on_next_logon": final_state == "PAUSED_RESOURCE",
                      "output_manifest_sha256": result.get("output_manifest_sha256"),
                      "progress": _progress()})
        _event("RUN_FINISHED", pid=os.getpid(), state=final_state,
               audit_status=result.get("audit_status"), output_manifest_sha256=result.get("output_manifest_sha256"))
        state["runner_log_sha256"] = __import__("v4_pipeline").sha256(LOG_PATH)
        write_json(STATUS_PATH, state)
        exit_code = 0 if final_state in {"COMPLETED", "COMPLETED_PARTIAL", "PAUSED_RESOURCE"} else 2
    except BaseException as exc:
        state.update({"state": "FAILED_TERMINAL", "phase": "FAILED", "heartbeat_utc": utc_now(),
                      "finished_utc": utc_now(), "error": f"{type(exc).__name__}:{exc}",
                      "progress": _progress()})
        write_json(STATUS_PATH, state)
        _event("RUN_FAILED", pid=os.getpid(), error=state["error"])
        exit_code = 2
    finally:
        stop.set()
        if heartbeat_thread is not None:
            heartbeat_thread.join(timeout=5)
        _release_lock(lock)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
