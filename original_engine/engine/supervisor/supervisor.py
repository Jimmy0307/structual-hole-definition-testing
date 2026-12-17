"""Offline supervisor daemon for the structural-hole benchmark plugin lane (no network, no LLM).

Runs prepare / pilot / production / accept jobs from a persistent SQLite queue as isolated subprocesses
(harness scripts), with wall-time and RSS caps, bounded retry for transient I/O only (exit 5), BLOCKED for
oracle/gate/resource failures (exit 2/3/4; never retried, never masked), crash-safe resume from checkpoints,
single-instance lock, heartbeat, progress snapshot, idle-sleep inhibition, disk guard and graceful STOP.

Usage:
  python -B supervisor.py [--config cfg.json] [--max-parallel N] [--exit-when-idle] [--dry-run]
Exit: 0 normal stop, 10 another instance is running, 3 configuration/gate failure.
State: S\\state\\{queue.sqlite, supervisor.lock, heartbeat.json, progress.json, STOP}; log: S\\logs\\supervisor.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
import traceback
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
HARNESS = HERE.parent / "harness"
for _p in (str(HERE), str(HARNESS)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shb_io import (  # noqa: E402
    EXIT_ALREADY_RUNNING, EXIT_DISK_RESERVE_PAUSE, EXIT_GATE_FAIL, EXIT_ORACLE_FAIL, EXIT_PASS, EXIT_RESOURCE_EXCEEDED, EXIT_TRANSIENT_IO,
    append_jsonl, atomic_write_bytes, emit, install_offline_guard, utc_now, utc_stamp, write_once_json,
)

install_offline_guard()

import sv_proc as proc  # noqa: E402
import sv_reconcile  # noqa: E402
from shb_config import ensure_under_root, load_config, root as root_of  # noqa: E402
from sv_planner import ACCEPTED_GUARD_CODE, RUN_KINDS, blocked_cells_summary, is_accepted, plan  # noqa: E402
import shb_effective_status as m2_status  # noqa: E402
from sv_store import BLOCKED, DONE, PENDING, RETRY, RUNNING, JobStore  # noqa: E402
from sv_tier import TierGate  # noqa: E402

PAUSED_DISK_LOW = "PAUSED_DISK_LOW"
GiB = 1024 ** 3
SUSPEND_GAP_SECONDS = 60.0  # the loop polls every few seconds; a longer low-CPU gap means the machine slept
SCRIPT = {"prepare": "prepare_cells.py", "pilot_run_1": "cell_exec.py", "pilot_run_2": "cell_exec.py", "run": "cell_exec.py",
          "accept": "accept_cells.py"}
BLOCK_CODES = {EXIT_ORACLE_FAIL: "ORACLE_FAIL", EXIT_GATE_FAIL: "GATE_FAIL", EXIT_RESOURCE_EXCEEDED: "RESOURCE_EXCEEDED"}


class Supervisor:
    def __init__(self, cfg: dict[str, Any], *, max_parallel: int | None, exit_when_idle: bool, dry_run: bool) -> None:
        self.cfg = cfg
        self.sv = cfg["supervisor"]
        self.root = root_of(cfg)
        self.state = ensure_under_root(cfg, self.root / "state")
        self.logs = ensure_under_root(cfg, self.root / "logs")
        self.log_path = self.logs / "supervisor.jsonl"
        self.stop_path = self.state / "STOP"
        self.exit_when_idle = exit_when_idle
        self.dry_run = dry_run
        self.max_parallel = int(max_parallel or self.sv["max_parallel"])
        self.ram_budget = int(proc.total_ram_bytes() * float(self.sv["ram_fraction"]))
        # dispatch pauses at the same reserve the harness enforces (disk_reserve_bytes, 12 GiB) unless overridden
        self.disk_min_free = int(self.sv.get("disk_min_free_bytes") or cfg["disk_reserve_bytes"])
        self.disk_recheck = float(self.sv.get("disk_recheck_seconds", 300.0))
        self.children: dict[str, dict[str, Any]] = {}
        self.stopping = False
        self.force_stop = False
        self.signal_count = 0
        self.inhibitor = proc.SleepInhibitor()
        self.status = "STARTING"
        self.disk_paused_until = 0.0
        self.last_disk_free: int | None = None
        self.last_plan = 0.0
        self.last_beat = 0.0
        self.last_snapshot = 0.0
        self.last_tick = (0.0, 0.0)
        self.snapshot_dirty = False
        self.lock_record: dict[str, Any] | None = None
        self.started_utc = utc_now()
        self.store: JobStore | None = None
        self.tier_gate = TierGate(cfg, self.state, self.logs, self.log)

    # -- logging / state files ----------------------------------------------------------------------------------
    def log(self, event: str, **fields: Any) -> None:
        append_jsonl(self.log_path, {"ts": utc_now(), "pid": os.getpid(), "event": event, **fields})

    def _write_state(self, name: str, value: dict[str, Any]) -> None:
        payload = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=str) + "\n").encode("utf-8")
        for attempt in range(5):
            try:
                atomic_write_bytes(self.state / name, payload)
                return
            except PermissionError:  # a reader (status.ps1) may hold the file briefly on Windows
                time.sleep(0.1 * (attempt + 1))
        self.log("STATE_WRITE_SKIPPED", file=name)

    def heartbeat(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self.last_beat < float(self.sv["heartbeat_seconds"]):
            return
        self.last_beat = now
        assert self.store is not None
        current = [{"job_id": j, "pid": c["popen"].pid, "elapsed_seconds": round(now - c["start"], 1),
                    "rss_bytes": c.get("rss", 0), "cpu_slot": c["slot"]} for j, c in sorted(self.children.items())]
        self._write_state("heartbeat.json", {
            "schema": "shb-offline-supervisor-heartbeat/1", "pid": os.getpid(), "status": self.status,
            "started_utc": self.started_utc, "updated_utc": utc_now(), "updated_epoch": now,
            "current_jobs": current, "counts": self.store.state_counts(), "stopping": self.stopping,
            "sleep_prevention_active": self.inhibitor.active, "max_parallel": self.max_parallel,
            "disk_free_bytes": self.last_disk_free, "disk_min_free_bytes": self.disk_min_free,
        })
        self._write_state("progress.json", self.progress())

    def progress(self) -> dict[str, Any]:
        assert self.store is not None
        jobs = self.store.all()
        accepted = sorted(str(p.relative_to(self.root / "accepted")) for p in (self.root / "accepted").glob("*/*/ACCEPTED_PRODUCTION_RESULT.json"))
        by_layer: dict[str, int] = {}
        for rel in accepted:
            group = Path(rel).parts[0]
            layer = group.split("@", 1)[1] if "@" in group else "assignee_projection"
            by_layer[layer] = by_layer.get(layer, 0) + 1
        pilots = sorted(str(p.relative_to(self.root / "accepted")) for p in (self.root / "accepted").glob("*/_pilot/*/PILOT_ACCEPTANCE.json"))
        blocked = [{"job_id": j["job_id"], "code": j["blocked_code"], "exit": j["last_exit_code"], "receipt": j["receipt_path"]}
                   for j in jobs if j["state"] == BLOCKED]
        pending_seconds = sum(j["est_seconds"] for j in jobs if j["state"] in (PENDING, RETRY) and j["kind"] in ("run", "pilot_run_1", "pilot_run_2"))
        return {
            "schema": "shb-offline-supervisor-progress/1", "updated_utc": utc_now(), "status": self.status,
            "counts_by_state": self.store.state_counts(), "counts_by_kind": self.store.counts(),
            "accepted_production_cells": len(accepted), "accepted_production_cells_by_layer": dict(sorted(by_layer.items())),
            "accepted_pilots": len(pilots), "accepted": accepted,
            "blocked_jobs": blocked, "cells_blocked_at_prepare": blocked_cells_summary(self.root),
            "estimated_pending_compute_seconds": round(pending_seconds, 1),
            "last_queue_snapshot": self.store.get_meta("last_snapshot"),
        }

    # -- lifecycle ----------------------------------------------------------------------------------------------
    def _on_signal(self, signum: int, _frame: Any) -> None:
        self.signal_count += 1
        self.stopping = True
        if self.signal_count >= 2:
            self.force_stop = True

    def dry_run_plan(self) -> int:
        """Plan once against an in-memory queue; write the would-be jobs and commands; touch no live state."""
        self.store = JobStore(Path(":memory:"))
        live = self.state / "queue.sqlite"
        if live.is_file():  # start from a read-only copy of the live queue so the report shows real next steps
            import sqlite3  # noqa: PLC0415

            source = sqlite3.connect(f"file:{live.as_posix()}?mode=ro", uri=True)
            try:
                source.backup(self.store.db)
            finally:
                source.close()
        try:
            stats = plan(self.cfg, self.store, lambda *a, **k: None, wait_for_prepare=False)
            jobs = sorted(self.store.all(), key=lambda j: (j["phase_rank"], j["est_seconds"], j["method_id"], j["window_id"], j["kind"]))
            report = {"schema": "shb-offline-supervisor-dry-run/1", "created_utc": utc_now(), "plan_stats": stats,
                      "max_parallel": self.max_parallel, "ram_budget_bytes": self.ram_budget,
                      "disk_free_bytes": proc.disk_free_bytes(self.root), "disk_min_free_bytes": self.disk_min_free,
                      "jobs": [{"job_id": j["job_id"], "state": j["state"], "command": self._command(j)} for j in jobs],
                      "blocked_cells_at_prepare": blocked_cells_summary(self.root)}
            out = ensure_under_root(self.cfg, self.logs / "dry_run" / f"DRY_RUN_{utc_stamp()}.json")
            write_once_json(out, report)
            emit({"dry_run_report": str(out), "jobs": len(jobs), "plan_stats": stats})
            return EXIT_PASS
        finally:
            self.store.close()

    def start(self) -> int:
        self.state.mkdir(parents=True, exist_ok=True)
        if self.dry_run:
            return self.dry_run_plan()
        if self.stop_path.exists():
            self.log("STOP_FILE_PRESENT_AT_START", path=str(self.stop_path))
            return EXIT_PASS
        try:
            self.lock_record = proc.acquire_instance_lock(self.state / "supervisor.lock", self.log)
        except proc.AlreadyRunning as exc:
            self.log("ALREADY_RUNNING", detail=str(exc))
            return EXIT_ALREADY_RUNNING
        signal.signal(signal.SIGINT, self._on_signal)
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, self._on_signal)
        self.store = JobStore(self.state / "queue.sqlite")
        try:
            self.log("SUPERVISOR_START", max_parallel=self.max_parallel, ram_budget_bytes=self.ram_budget,
                     config=self.cfg.get("config_path"), dry_run=self.dry_run)
            self.recover()
            return self.loop()
        except Exception as exc:  # noqa: BLE001  log and leave state consistent; jobs resume next start
            self.log("SUPERVISOR_CRASH", error=repr(exc), traceback=traceback.format_exc())
            raise
        finally:
            self.shutdown()

    def recover(self) -> None:
        """RUNNING rows from a previous life: kill orphans still alive, then RECONCILE before resuming (C1 round 10):
        a run whose verified execution receipt is on disk, or an accept whose record for this manifest exists, is
        marked DONE without a launch; everything else resumes from its checkpoints with the reason logged."""
        assert self.store is not None
        for job in self.store.by_state(RUNNING):
            alive = proc.pid_matches(job["pid"], job["pid_create_time"])
            if alive:
                proc.kill_tree(job["pid"])
            decision, reason, receipt = sv_reconcile.reconcile(self.root, job)
            if decision == sv_reconcile.RECONCILED_DONE:
                self.store.update(job["job_id"], state=DONE, pid=None, pid_create_time=None, cpu_slot=None,
                                  finished=time.time(), last_exit_code=EXIT_PASS, receipt_path=receipt)
                self.log("RESUME_RECONCILED", job_id=job["job_id"], orphan_was_alive=alive, reason=reason, receipt=receipt)
                if job["kind"] == "accept":
                    self.snapshot_dirty = True
                continue
            self.store.update(job["job_id"], state=PENDING, pid=None, pid_create_time=None, cpu_slot=None)
            self.log("RESUME_AFTER_RESTART", job_id=job["job_id"], orphan_was_alive=alive, reconcile=reason)

    def shutdown(self) -> None:
        for job_id, child in list(self.children.items()):
            proc.kill_tree(child["popen"].pid)
            if self.store is not None:
                self.store.update(job_id, state=PENDING, pid=None, pid_create_time=None, cpu_slot=None)
            self.log("CHILD_STOPPED_FOR_RESUME", job_id=job_id)
        self.children.clear()
        self.inhibitor.release()
        if self.store is not None:
            if self.snapshot_dirty:
                self.snapshot(force=True)
            self.status = "STOPPED"
            self.heartbeat(force=True)
            self.store.close()
        if self.stop_path.exists() and self.stopping and not self.force_stop:
            try:
                os.replace(self.stop_path, self.state / f"STOP.consumed-{int(time.time())}")
            except OSError:
                pass
        if self.lock_record:
            proc.release_instance_lock(self.state / "supervisor.lock", self.lock_record)
        self.log("SUPERVISOR_EXIT")

    # -- main loop ----------------------------------------------------------------------------------------------
    def loop(self) -> int:
        assert self.store is not None
        poll = float(self.sv["poll_seconds"])
        while True:
            self._credit_suspend_gap()
            if self.stop_path.exists() and not self.stopping:
                self.stopping = True
                self.log("STOP_REQUESTED", via="STOP file")
            if self.force_stop:
                self.log("FORCE_STOP", children=list(self.children))
                return EXIT_PASS
            self.reap()
            self.store.propagate_blocked_dependencies()
            now = time.time()
            if not self.stopping and now - self.last_plan >= float(self.sv["plan_seconds"]):
                self.last_plan = now
                try:
                    stats = plan(self.cfg, self.store, self.log)
                    if stats["new_jobs"]:
                        self.log("PLAN", **stats)
                except Exception as exc:  # noqa: BLE001  planning failure must not stop running jobs
                    self.log("PLAN_FAILED", error=repr(exc), traceback=traceback.format_exc()[-3000:])
                self.store.propagate_blocked_dependencies()
            if not self.stopping:
                self.dispatch()
            work = self.store.by_state(PENDING, RETRY, RUNNING)
            self.inhibitor.set(bool(work) or bool(self.children))
            if self.status != PAUSED_DISK_LOW:
                self.status = "STOPPING" if self.stopping else ("RUNNING" if self.children else ("IDLE" if not work else "WAITING"))
            self.snapshot()
            self.heartbeat()
            if self.stopping and not self.children:
                self.log("GRACEFUL_STOP_COMPLETE")
                return EXIT_PASS
            if self.exit_when_idle and not self.children and not work and now - self.last_plan < float(self.sv["plan_seconds"]) * 4:
                if not self.store.by_state(PENDING, RETRY, RUNNING):
                    self.log("IDLE_EXIT")
                    return EXIT_PASS
            time.sleep(poll)

    def _credit_suspend_gap(self) -> None:
        """System sleep / lid close: not charged to running jobs' wall limits.

        A loop gap counts as a suspension only if the supervisor used ~no CPU during it AND, per child, that child
        also used ~no CPU during it (so time the supervisor spent busy, or a child spent computing, is never credited).
        """
        now, cpu = time.time(), sum(os.times()[:2])
        last_now, last_cpu = self.last_tick
        self.last_tick = (now, cpu)
        gap = now - last_now
        suspended = bool(last_now) and gap > SUSPEND_GAP_SECONDS and (cpu - last_cpu) < 0.5 * gap
        credited = []
        for job_id, child in self.children.items():
            child_cpu = proc.tree_cpu_seconds(child["popen"].pid)
            previous = child.get("cpu_seen")
            child["cpu_seen"] = child_cpu
            if suspended and previous is not None and (child_cpu - previous) < 0.5 * gap:
                child["start"] += gap
                credited.append(job_id)
        if suspended:
            self.disk_paused_until = 0.0
            self.log("SUSPEND_GAP_CREDITED", gap_seconds=round(gap, 1), credited_jobs=sorted(credited),
                     not_credited_jobs=sorted(set(self.children) - set(credited)))

    def _disk_ok(self) -> bool:
        now = time.time()
        if now < self.disk_paused_until:
            return False
        self.last_disk_free = proc.disk_free_bytes(self.root)
        if self.last_disk_free < self.disk_min_free:
            self.disk_paused_until = now + self.disk_recheck
            if self.status != PAUSED_DISK_LOW:
                self.log(PAUSED_DISK_LOW, free_bytes=self.last_disk_free, min_free_bytes=self.disk_min_free,
                         recheck_seconds=self.disk_recheck)
            self.status = PAUSED_DISK_LOW
            self.heartbeat(force=True)
            return False
        if self.status == PAUSED_DISK_LOW:
            self.log("DISK_OK_RESUMING", free_bytes=self.last_disk_free)
            self.status = "RUNNING"
        return True

    def _reservation(self, job: dict[str, Any]) -> int:
        if job["kind"] == "prepare":
            return int(self.sv["prepare_rss_bytes"])
        if job["kind"] == "accept":
            return int(self.sv["min_reservation_bytes"])
        return min(int(job["rss_limit"]), max(int(job["est_rss_bytes"]), int(self.sv["min_reservation_bytes"])))

    def dispatch(self) -> None:
        assert self.store is not None
        if len(self.children) >= self.max_parallel:
            return
        candidates = self._drop_accepted_cells(self.store.runnable(time.time()))
        if not candidates:
            return
        if not self._disk_ok():
            return
        if any(c.get("tier") for c in self.children.values()):
            return  # an exclusive tier cell is running: nothing else starts beside it
        reserved = sum(c["reservation"] for c in self.children.values())
        measured = sum(proc.tree_rss(c["popen"].pid) for c in self.children.values())
        running_kinds = {c["job"]["kind"] for c in self.children.values()}
        prepare_pending = any(c["kind"] == "prepare" for c in candidates)
        tier_candidates = [j for j in candidates if self.tier_gate.valid(self.tier_gate.tier_of(j))]
        for job in candidates:
            if len(self.children) >= self.max_parallel:
                break
            if job["kind"] == "prepare" and "prepare" in running_kinds:
                continue
            if job["kind"] != "prepare" and ("prepare" in running_kinds or prepare_pending):
                continue  # manifests may change (new code/plugin fingerprint): every other job waits for prepare
            tier = self.tier_gate.tier_of(job)
            if tier is not None:
                if self._dispatch_tier(job, tier, tier_candidates):
                    break  # exclusive: nothing else starts this round
                continue
            need = self._reservation(job)
            if self.children and (reserved + need > self.ram_budget or measured + need > self.ram_budget):
                continue
            self.launch(job)
            reserved += need
            running_kinds.add(job["kind"])

    def _drop_accepted_cells(self, candidates: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """C1 rule 1 (defence in depth beside the planner): a run-kind job whose queue cell is already ACCEPTED is
        BLOCKED at dispatch and never launched, whatever its binding or run version."""
        assert self.store is not None
        kept = []
        for job in candidates:
            if job["kind"] in RUN_KINDS and is_accepted(self.root, job["method_id"], job["window_id"]):
                self.store.update(job["job_id"], state=BLOCKED, blocked_code=ACCEPTED_GUARD_CODE)
                self.log("ACCEPTED_CELL_JOB_BLOCKED", job_id=job["job_id"], code=ACCEPTED_GUARD_CODE, where="dispatch")
                continue
            m2_code = m2_status.dispatch_block_code(self.cfg, job)
            if m2_code:  # M2 round 10 item 5: same adjudication version at prepare and dispatch
                self.store.update(job["job_id"], state=BLOCKED, blocked_code=m2_code)
                self.log("M2_VIEW_JOB_BLOCKED", job_id=job["job_id"], code=m2_code, where="dispatch")
                continue
            kept.append(job)
        return kept

    def _dispatch_tier(self, job: dict[str, Any], tier: dict[str, Any], tier_candidates: list[dict[str, Any]]) -> bool:
        """Exclusive tier cell: launch, wait, or BLOCK (no safe system margin / failed tier pilot). True if launched."""
        assert self.store is not None
        verdict, detail = self.tier_gate.decide(job, tier, len(self.children), tier_candidates, self.store)
        if verdict == "WAIT":
            return False
        receipt = self.tier_gate.write_decision_receipt(job, verdict, detail)
        if verdict == "BLOCK":
            self.store.update(job["job_id"], state=BLOCKED, blocked_code=detail["code"], receipt_path=str(receipt))
            parked = self.tier_gate.on_margin_block(job, tier, self.store) if detail["code"].startswith("BLOCKED_RESOURCE") else []
            self.log("TIER_JOB_BLOCKED", job_id=job["job_id"], code=detail["code"], receipt=str(receipt), parked=len(parked))
            return False
        self.launch(job, tier=tier)
        return True

    def _command(self, job: dict[str, Any]) -> list[str]:
        cmd = [proc.child_python(self.sv.get("python_exe", "")), "-B", str(HARNESS / SCRIPT[job["kind"]])]
        if job["kind"] in ("pilot_run_1", "pilot_run_2", "run"):
            cmd += ["--manifest", job["manifest_path"], "--run-id", job["run_id"]]
        elif job["kind"] == "accept":
            cmd += ["--manifest", job["manifest_path"]]
        if self.cfg.get("config_path"):
            cmd += ["--config", self.cfg["config_path"]]
        return cmd

    def launch(self, job: dict[str, Any], tier: dict[str, Any] | None = None) -> None:
        assert self.store is not None
        used = {c["slot"] for c in self.children.values()}
        slot = next(i for i in range(self.max_parallel + 1) if i not in used)
        launches = job["launches"] + 1
        safe = job["job_id"].replace("|", "__")
        out = ensure_under_root(self.cfg, self.logs / "jobs" / safe / f"launch-{launches:03d}.out.log")
        err = out.with_name(f"launch-{launches:03d}.err.log")
        env = dict(os.environ)
        env.update({"SHB_CPU_SLOT": str(slot), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
                    "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "SHB_ASSERT_OFFLINE": "1"})
        cmd = self._command(job)
        popen = proc.launch(cmd, out, err, env, self.sv.get("child_priority") == "below_normal")
        self.children[job["job_id"]] = {"popen": popen, "job": job, "start": time.time(), "slot": slot,
                                        "reservation": self._reservation(job), "out": out, "err": err, "peak_rss": 0,
                                        "launch": launches, "tier": tier,
                                        "trace_path": out.with_name(f"launch-{launches:03d}.memtrace.jsonl") if tier else None}
        self.store.update(job["job_id"], state=RUNNING, pid=popen.pid, pid_create_time=proc.create_time(popen.pid),
                          cpu_slot=slot, started=time.time(), launches=launches)
        if tier:  # launch-time sample: every tier run has >= 1 memory-trace sample, even if it ends before the first poll
            self.tier_gate.trace(self.children[job["job_id"]], proc.tree_rss(popen.pid))
        self.log("JOB_START", job_id=job["job_id"], pid=popen.pid, cmd=cmd, launch=launches, cpu_slot=slot)

    def reap(self) -> None:
        assert self.store is not None
        for job_id, child in list(self.children.items()):
            popen, job = child["popen"], child["job"]
            code = popen.poll()
            if code is None:
                rss = proc.tree_rss(popen.pid)
                child["rss"] = rss
                child["peak_rss"] = max(child["peak_rss"], rss)
                elapsed = time.time() - child["start"]
                reason = None
                if elapsed > float(job["wall_limit"]):
                    reason = f"SUPERVISOR_WALL_LIMIT:{elapsed:.0f}>{job['wall_limit']:.0f}"
                elif rss > int(job["rss_limit"]):
                    reason = f"SUPERVISOR_RSS_LIMIT:{rss}>{job['rss_limit']}"
                if child.get("tier"):  # memory trace every poll; kill if the system RAM margin is breached
                    reason = self.tier_gate.trace(child, rss) or reason
                if reason:
                    proc.kill_tree(popen.pid)
                    try:
                        popen.wait(timeout=30)
                    except subprocess.TimeoutExpired:
                        self.log("CHILD_WAIT_TIMEOUT_AFTER_KILL", job_id=job_id, pid=popen.pid)
                        proc.kill_tree(popen.pid)
                    self.finish(job_id, child, EXIT_RESOURCE_EXCEEDED, killed_reason=reason)
                continue
            self.finish(job_id, child, code)

    def _harness_receipt(self, job: dict[str, Any]) -> str | None:
        if job["kind"] not in ("pilot_run_1", "pilot_run_2", "run"):
            return None
        attempt = self.root / "attempts" / job["method_id"] / job["window_id"] / job["run_id"]
        failures = sorted(attempt.glob("FAILURE_RECEIPT_*.json"))
        if (attempt / "EXECUTION_RECEIPT.json").is_file():
            return str(attempt / "EXECUTION_RECEIPT.json")
        return str(failures[-1]) if failures else None

    def finish(self, job_id: str, child: dict[str, Any], code: int, killed_reason: str | None = None) -> None:
        assert self.store is not None
        job = self.store.get(job_id) or child["job"]
        del self.children[job_id]
        now = time.time()
        receipt = self._harness_receipt(job)
        fields: dict[str, Any] = {"pid": None, "pid_create_time": None, "cpu_slot": None, "finished": now,
                                  "last_exit_code": code, "receipt_path": receipt}
        if code == EXIT_PASS:
            fields["state"] = DONE
            if job["kind"] == "accept" and (self.root / "accepted" / job["method_id"] / job["window_id"] / "ACCEPTED_PRODUCTION_RESULT.json").is_file():
                self.snapshot_dirty = True  # pilot-only acceptances (no queue row) never enter the queue snapshot
            if job["kind"] in ("prepare", "accept"):
                self.last_plan = 0.0
        elif code == EXIT_DISK_RESERVE_PAUSE:  # disk below reserve: pause dispatch and retry later, never a block
            fields.update(state=RETRY, next_eligible=now + self.disk_recheck)
            self.disk_paused_until = now + self.disk_recheck
            self.log("DISK_RESERVE_PAUSE_RETRY", job_id=job_id, recheck_seconds=self.disk_recheck)
        elif code == EXIT_TRANSIENT_IO and job["transient_retries"] < int(self.sv["transient_max_retries"]):
            retries = job["transient_retries"] + 1
            delay = float(self.sv["backoff_base_seconds"]) * (2 ** (retries - 1))
            fields.update(state=RETRY, transient_retries=retries, next_eligible=now + delay)
        elif code == EXIT_TRANSIENT_IO:
            fields.update(state=BLOCKED, blocked_code="TRANSIENT_IO_RETRIES_EXHAUSTED")
        else:
            fields.update(state=BLOCKED, blocked_code=killed_reason or BLOCK_CODES.get(code, f"UNEXPECTED_EXIT_{code}"))
        self.store.update(job_id, **fields)
        record = {
            "schema": "shb-offline-supervisor-job-receipt/1", "job_id": job_id, "kind": job["kind"],
            "method_id": job["method_id"], "window_id": job["window_id"], "run_id": job["run_id"],
            "manifest_path": job["manifest_path"], "launch": child["launch"], "exit_code": code,
            "outcome_state": fields["state"], "blocked_code": fields.get("blocked_code"),
            "transient_retries": fields.get("transient_retries", job["transient_retries"]),
            "killed_by_supervisor": killed_reason, "wall_seconds": round(now - child["start"], 3),
            "peak_tree_rss_bytes_sampled": child["peak_rss"], "stdout_log": str(child["out"]), "stderr_log": str(child["err"]),
            "harness_receipt": receipt, "finished_utc": utc_now(),
            "resource_tier": (child.get("tier") or {}).get("tier_id"), "memory_trace": self.tier_gate.trace_record(child),
        }
        safe = job_id.replace("|", "__")
        write_once_json(ensure_under_root(self.cfg, self.logs / "job_receipts" / f"{safe}__launch-{child['launch']:03d}.json"), record)
        self.log("JOB_END", **{k: record[k] for k in ("job_id", "exit_code", "outcome_state", "blocked_code", "wall_seconds", "harness_receipt")})
        self.tier_gate.on_finish(job, child, fields["state"], self.store, fields.get("blocked_code"))

    def snapshot(self, force: bool = False) -> None:
        if not self.snapshot_dirty or self.store is None:
            return
        idle = not self.children
        if not force and not idle and time.time() - self.last_snapshot < float(self.sv["snapshot_min_interval_seconds"]):
            return
        try:
            from queue_snapshot import write_snapshot  # noqa: PLC0415

            receipt = write_snapshot(self.cfg)
            self.store.set_meta("last_snapshot", {"path": receipt["snapshot_path"], "sha256": receipt["snapshot_sha256"],
                                                  "new_offline_acceptances": receipt["new_offline_acceptances"], "utc": receipt["created_utc"]})
            self.snapshot_dirty = False
            self.last_snapshot = time.time()
            self.log("QUEUE_SNAPSHOT", path=receipt["snapshot_path"], new_offline_acceptances=receipt["new_offline_acceptances"])
        except Exception as exc:  # noqa: BLE001  snapshot failure is logged; jobs continue
            self.last_snapshot = time.time()
            self.log("QUEUE_SNAPSHOT_FAILED", error=repr(exc), traceback=traceback.format_exc()[-3000:])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline supervisor for the structural-hole benchmark plugin lane.")
    parser.add_argument("--config")
    parser.add_argument("--max-parallel", type=int)
    parser.add_argument("--exit-when-idle", action="store_true", help="exit once no job is pending/running (tests, one-shot runs)")
    parser.add_argument("--dry-run", action="store_true", help="plan once, write heartbeat/progress, launch nothing")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"CONFIG_LOAD_FAILED: {exc}\n") if sys.stderr else None
        return EXIT_GATE_FAIL
    return Supervisor(cfg, max_parallel=args.max_parallel, exit_when_idle=args.exit_when_idle, dry_run=args.dry_run).start()


if __name__ == "__main__":
    raise SystemExit(main())
