"""P4 resource-tier gate for the offline supervisor (exclusive high-memory cells).

A tier cell (manifest ``effective_resource_limits.resource_tier``) is dispatched only when:
  * no other child is running and none has ended within ``tier_settle_seconds`` (exclusive, single worker);
  * physical RAM available minus the cell's estimate keeps >= ``system_available_margin_bytes`` and the commit
    headroom (commit limit - commit total) minus the estimate keeps >= ``commit_headroom_margin_bytes``;
    otherwise the job is BLOCKED ``BLOCKED_RESOURCE:SYSTEM_MARGIN`` (never forced; see requeue_margin_blocked.py);
  * the tier pilot has passed: until then only the cheapest tier cell (min est RSS, est seconds, job id) may run; it
    passes when its accept job is DONE and every run of the cell kept the margin in its memory trace. If the tier
    pilot fails, every pending tier job is BLOCKED ``TIER_PILOT_FAILED`` (no further tier cell starts).
While a tier child runs, nothing else is launched, a memory trace (tree RSS, system available, commit) is appended
every poll, and the child is stopped if system available RAM or commit headroom falls below its margin; that stop is
an external-pressure event (``BLOCKED_RESOURCE:SYSTEM_MARGIN_DURING_RUN``, requeueable), not a cell failure.
The tier is always re-read from the current config by id; a manifest tier that differs from it is BLOCKED, and an
unreadable manifest or pilot-state file makes the job WAIT (never treated as a non-tier job). The pilot state is
bound to the canonical hash of the configured tier: a tier edit starts a fresh tier pilot.
"""
from __future__ import annotations

import ctypes
import json
import sys
import time
from pathlib import Path
from typing import Any, Callable

import psutil

from shb_io import append_jsonl, atomic_write_bytes, canonical_sha256, sha256_file, utc_now, write_once_json
from sv_store import BLOCKED, DONE, PENDING, RETRY, RUNNING

RUN_KINDS = ("pilot_run_1", "pilot_run_2", "run")
MARGIN_CODE = "BLOCKED_RESOURCE:SYSTEM_MARGIN"
PILOT_FAILED_CODE = "TIER_PILOT_FAILED"
MARGIN_RUN_PREFIX = MARGIN_CODE + "_DURING_RUN:"
NOT_CONFIGURED_CODE = "RESOURCE_TIER_NOT_CONFIGURED"
PILOT_NOT_RUN_CODE = "BLOCKED_RESOURCE:SYSTEM_MARGIN_TIER_PILOT_NOT_RUN"


def system_memory() -> dict[str, int]:
    """Physical available/total and Windows commit total/limit (bytes). Commit falls back to virtual memory."""
    vm = psutil.virtual_memory()
    out = {"available": int(vm.available), "total": int(vm.total), "commit_total": 0, "commit_limit": 0}
    if sys.platform == "win32":
        class _PerfInfo(ctypes.Structure):
            _fields_ = [("cb", ctypes.c_ulong), ("CommitTotal", ctypes.c_size_t), ("CommitLimit", ctypes.c_size_t),
                        ("CommitPeak", ctypes.c_size_t), ("PhysicalTotal", ctypes.c_size_t),
                        ("PhysicalAvailable", ctypes.c_size_t), ("SystemCache", ctypes.c_size_t),
                        ("KernelTotal", ctypes.c_size_t), ("KernelPaged", ctypes.c_size_t),
                        ("KernelNonpaged", ctypes.c_size_t), ("PageSize", ctypes.c_size_t),
                        ("HandleCount", ctypes.c_ulong), ("ProcessCount", ctypes.c_ulong), ("ThreadCount", ctypes.c_ulong)]
        info = _PerfInfo()
        info.cb = ctypes.sizeof(_PerfInfo)
        if ctypes.windll.psapi.GetPerformanceInfo(ctypes.byref(info), info.cb):
            out["commit_total"] = int(info.CommitTotal * info.PageSize)
            out["commit_limit"] = int(info.CommitLimit * info.PageSize)
            return out
    swap = psutil.swap_memory()
    out["commit_total"] = int(vm.used + swap.used)
    out["commit_limit"] = int(vm.total + swap.total)
    return out


class TierGate:
    def __init__(self, cfg: dict[str, Any], state_dir: Path, logs_dir: Path, log: Callable[..., None],
                 memory: Callable[[], dict[str, int]] = system_memory) -> None:
        self.cfg = cfg
        self.state_dir = state_dir
        self.logs_dir = logs_dir
        self.log = log
        self.memory = memory
        self.settle = float(cfg["supervisor"].get("tier_settle_seconds", 15.0))
        self._tiers: dict[str, dict[str, Any] | None] = {}
        self.last_child_end = time.time()  # after a (re)start, orphans may just have been killed: settle first

    # -- tier lookup --------------------------------------------------------------------------------------------
    def tier_of(self, job: dict[str, Any]) -> dict[str, Any] | None:
        if job["kind"] not in RUN_KINDS or not job.get("manifest_path"):
            return None
        path = job["manifest_path"]
        if path not in self._tiers:
            try:
                manifest = json.loads(Path(path).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                # never cache, never fail open: the job waits until its manifest can be read
                return {"tier_id": None, "invalid": "MANIFEST_UNREADABLE"}
            embedded = (manifest.get("effective_resource_limits") or {}).get("resource_tier")
            if embedded is None:
                self._tiers[path] = None
            else:
                current = next((t for t in self.cfg.get("resource_tiers") or [] if t.get("tier_id") == embedded.get("tier_id")), None)
                self._tiers[path] = dict(current) if current == embedded else {"tier_id": embedded.get("tier_id"), "invalid": NOT_CONFIGURED_CODE}
        return self._tiers[path]

    @staticmethod
    def valid(tier: dict[str, Any] | None) -> bool:
        return bool(tier) and not tier.get("invalid")

    @staticmethod
    def tier_sha256(tier: dict[str, Any]) -> str:
        return canonical_sha256(tier)

    @staticmethod
    def cell_key(job: dict[str, Any]) -> str:
        return f"{job['method_id']}|{job['window_id']}|v{int(job['version']):03d}"

    # -- persisted tier-pilot state -----------------------------------------------------------------------------
    def _pilot_path(self, tier_id: str) -> Path:
        return self.state_dir / f"TIER_PILOT_{tier_id}.json"

    def pilot_state(self, tier_id: str) -> dict[str, Any]:
        path = self._pilot_path(tier_id)
        for attempt in range(2):  # one retry: a transient lock (e.g. antivirus scan) must not drop pilot bookkeeping
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {}
            except (OSError, ValueError) as exc:
                if attempt == 0:
                    time.sleep(0.2)
                    continue
                self.log("TIER_PILOT_STATE_UNREADABLE", tier_id=tier_id, path=str(path), error=str(exc))
        return {"status": "UNREADABLE"}  # never silently forget a FAIL: callers wait

    def _save_pilot_state(self, tier_id: str, state: dict[str, Any]) -> None:
        payload = (json.dumps(state, sort_keys=True, indent=2) + "\n").encode("utf-8")
        atomic_write_bytes(self._pilot_path(tier_id), payload)

    # -- dispatch decision --------------------------------------------------------------------------------------
    def _alive(self, store, cell: str) -> bool:
        """True if the cell still has a pending/retry/running job (unknown store -> assume alive)."""
        if store is None:
            return True
        return any(self.cell_key(r) == cell for r in store.by_state(PENDING, RETRY, RUNNING) if r["kind"] != "prepare")

    def decide(self, job: dict[str, Any], tier: dict[str, Any], children: int, tier_candidates: list[dict[str, Any]],
               store=None) -> tuple[str, dict[str, Any]]:
        """("LAUNCH" | "WAIT" | "BLOCK", detail)."""
        if tier.get("invalid") == NOT_CONFIGURED_CODE:
            return "BLOCK", {"code": f"{NOT_CONFIGURED_CODE}:{tier.get('tier_id')}"}
        if tier.get("invalid"):
            return "WAIT", {"reason": tier["invalid"]}
        tier_id = tier["tier_id"]
        state = self.pilot_state(tier_id)
        if state.get("status") == "UNREADABLE":
            return "WAIT", {"reason": "TIER_PILOT_STATE_UNREADABLE"}
        if state.get("status") and state.get("tier_sha256") != self.tier_sha256(tier):
            # the tier configuration changed since this pilot state was written: a fresh tier pilot is required
            self.log("TIER_PILOT_STATE_SUPERSEDED", tier_id=tier_id, old_status=state.get("status"))
            state = {"superseded": state.get("superseded", []) + [{k: v for k, v in state.items() if k != "superseded"}]}
            self._save_pilot_state(tier_id, state)
        if state.get("status") == "FAIL":
            return "BLOCK", {"code": PILOT_FAILED_CODE, "pilot": state.get("cell")}
        if tier.get("tier_pilot_required") and state.get("status") != "PASS":
            selected = state.get("cell")
            if selected is not None and not self._alive(store, selected):
                # the selected pilot cell was superseded (re-prepare) or parked before it ran: select again
                history = state.get("abandoned", []) + [{"cell": selected, "utc": utc_now(), "runs": state.get("runs", {})}]
                self.log("TIER_PILOT_ABANDONED", tier_id=tier_id, cell=selected)
                state, selected = {**{k: state[k] for k in ("superseded",) if k in state}, "abandoned": history}, None
            if selected is None:
                own = [j for j in tier_candidates if self.valid(self.tier_of(j)) and self.tier_of(j)["tier_id"] == tier_id]
                cheapest = min(own, key=lambda j: (int(j["est_rss_bytes"]), float(j["est_seconds"]), j["job_id"]))
                selected = self.cell_key(cheapest)
                state = {**state, "tier_id": tier_id, "tier_sha256": self.tier_sha256(tier), "status": "SELECTED",
                         "cell": selected, "selected_utc": utc_now(),
                         "selected_job": cheapest["job_id"], "est_rss_bytes": int(cheapest["est_rss_bytes"]),
                         "est_seconds": float(cheapest["est_seconds"]), "runs": {}}
                self._save_pilot_state(tier_id, state)
                self.log("TIER_PILOT_SELECTED", tier_id=tier_id, cell=selected, job_id=cheapest["job_id"])
            if self.cell_key(job) != selected:
                return "WAIT", {"reason": "TIER_PILOT_PENDING", "pilot": selected}
        if children or time.time() - self.last_child_end < self.settle:
            return "WAIT", {"reason": "EXCLUSIVE_WAIT_FOR_IDLE"}
        mem = self.memory()
        need = int(job["est_rss_bytes"])
        headroom = mem["commit_limit"] - mem["commit_total"]
        detail = {"available_bytes": mem["available"], "need_bytes": need, "commit_headroom_bytes": headroom,
                  "system_margin_bytes": int(tier["system_available_margin_bytes"]),
                  "commit_margin_bytes": int(tier["commit_headroom_margin_bytes"]), "memory_at_check": mem}
        if mem["available"] - need < detail["system_margin_bytes"] or headroom - need < detail["commit_margin_bytes"]:
            detail["code"] = (f"{MARGIN_CODE}:available={mem['available']},need={need},margin={detail['system_margin_bytes']},"
                              f"commit_headroom={headroom}")
            return "BLOCK", detail
        return "LAUNCH", detail

    def write_decision_receipt(self, job: dict[str, Any], verdict: str, detail: dict[str, Any]) -> Path:
        safe = job["job_id"].replace("|", "__")
        path = self.logs_dir / "job_receipts" / f"{safe}__tier-{verdict.lower()}-{int(time.time() * 1000)}.json"
        write_once_json(path, {"schema": "shb-offline-tier-decision/1", "job_id": job["job_id"], "verdict": verdict,
                               "tier": self.tier_of(job), "detail": detail, "utc": utc_now()})
        return path

    # -- live trace ---------------------------------------------------------------------------------------------
    def trace(self, child: dict[str, Any], tree_rss: int) -> str | None:
        """Append one memory sample; return a kill reason if the system margin is breached."""
        tier = child["tier"]
        mem = self.memory()
        sample = {"t": round(time.time() - child["start"], 2), "tree_rss": tree_rss, "available": mem["available"],
                  "commit_total": mem["commit_total"], "commit_limit": mem["commit_limit"]}
        stats = child.setdefault("trace_stats", {"samples": 0, "min_available": None, "max_tree_rss": 0, "max_commit_total": 0,
                                                 "min_commit_headroom": None, "trace_write_errors": 0})
        try:
            append_jsonl(child["trace_path"], sample)
        except OSError as exc:  # the cell keeps running; a pilot with an incomplete trace cannot PASS
            stats["trace_write_errors"] += 1
            self.log("TIER_TRACE_WRITE_FAILED", path=str(child["trace_path"]), error=str(exc))
        headroom = mem["commit_limit"] - mem["commit_total"]
        stats["min_commit_headroom"] = headroom if stats["min_commit_headroom"] is None else min(stats["min_commit_headroom"], headroom)
        stats["samples"] += 1
        stats["min_available"] = mem["available"] if stats["min_available"] is None else min(stats["min_available"], mem["available"])
        stats["max_tree_rss"] = max(stats["max_tree_rss"], tree_rss)
        stats["max_commit_total"] = max(stats["max_commit_total"], mem["commit_total"])
        if mem["available"] < int(tier["system_available_margin_bytes"]):
            return f"{MARGIN_RUN_PREFIX}available={mem['available']}<{tier['system_available_margin_bytes']}"
        if headroom < int(tier["commit_headroom_margin_bytes"]):
            return f"{MARGIN_RUN_PREFIX}commit_headroom={headroom}<{tier['commit_headroom_margin_bytes']}"
        return None

    def trace_record(self, child: dict[str, Any]) -> dict[str, Any] | None:
        path = child.get("trace_path")
        if path is None:
            return None
        return {"path": str(path), "sha256": sha256_file(path) if Path(path).is_file() else None,
                **(child.get("trace_stats") or {})}

    # -- outcome bookkeeping ------------------------------------------------------------------------------------
    def on_finish(self, job: dict[str, Any], child: dict[str, Any], state: str, store, blocked_code: str | None = None) -> None:
        self.last_child_end = time.time()
        tier = child.get("tier")
        if tier is not None:
            self._record_run(job, tier, child, state, store, blocked_code)
        elif job["kind"] == "accept":
            self._record_accept(job, state, store)

    def _record_run(self, job, tier, child, state, store, blocked_code=None) -> None:
        tier_id = tier["tier_id"]
        margin_stop = state == BLOCKED and (blocked_code or "").startswith(MARGIN_CODE)
        if margin_stop:  # external RAM pressure: park the other tier jobs as well; requeueable together
            parked = self.block_pending_tier_jobs(tier_id, store, PILOT_NOT_RUN_CODE)
            self.log("TIER_MARGIN_STOP", tier_id=tier_id, job_id=job["job_id"], code=blocked_code, parked=len(parked))
        pilot = self.pilot_state(tier_id)
        if pilot.get("status") != "SELECTED" or pilot.get("cell") != self.cell_key(job):
            return
        entry = {"state": state, "blocked_code": blocked_code, "trace": self.trace_record(child), "utc": utc_now()}
        if state != DONE:
            pilot.setdefault("attempts", []).append({"job_id": job["job_id"], **entry})
        if state == RETRY or margin_stop:  # transient (disk pause / IO retry) or external pressure: not a pilot verdict
            self._save_pilot_state(tier_id, pilot)
            return
        pilot.setdefault("runs", {})[job["job_id"]] = entry
        if state != DONE:
            pilot.update(status="FAIL", failed_utc=utc_now(), failed_job=job["job_id"])
            self._save_pilot_state(tier_id, pilot)
            self.log("TIER_PILOT_FAILED", tier_id=tier_id, job_id=job["job_id"])
            self.block_pending_tier_jobs(tier_id, store)
            return
        self._save_pilot_state(tier_id, pilot)

    def _record_accept(self, job, state, store) -> None:
        for tier in self.cfg.get("resource_tiers") or []:
            pilot = self.pilot_state(tier["tier_id"])
            if pilot.get("status") != "SELECTED" or pilot.get("cell") != self.cell_key(job):
                continue
            runs = pilot.get("runs") or {}
            deps = job.get("depends_on") or []
            expected = json.loads(deps) if isinstance(deps, str) else list(deps)
            margin = int(tier["system_available_margin_bytes"])
            missing = [d for d in expected if d not in runs]
            traces_ok = bool(expected) and not missing and all(
                runs[d]["state"] == DONE and runs[d].get("trace") and runs[d]["trace"].get("samples")
                and not runs[d]["trace"].get("trace_write_errors")
                and (runs[d]["trace"].get("min_available") or 0) >= margin
                and (runs[d]["trace"].get("max_tree_rss") or 0) <= int(tier["max_rss_bytes"])
                for d in expected)
            ok = state == DONE and traces_ok
            pilot.update(status="PASS" if ok else "FAIL", decided_utc=utc_now(), accept_job=job["job_id"],
                         accept_state=state, traces_within_margin=traces_ok, expected_runs=expected, missing_runs=missing)
            self._save_pilot_state(tier["tier_id"], pilot)
            self.log("TIER_PILOT_PASS" if ok else "TIER_PILOT_FAILED", tier_id=tier["tier_id"], cell=pilot["cell"])
            if not ok:
                self.block_pending_tier_jobs(tier["tier_id"], store)

    def on_margin_block(self, job: dict[str, Any], tier: dict[str, Any], store) -> list[str]:
        """A tier job could not start (no safe margin): park every other pending job of the tier as well (one decision,
        one receipt, instead of re-checking each against the same RAM state), so the supervisor can go IDLE;
        requeue_margin_blocked.py releases them together once RAM is available."""
        return self.block_pending_tier_jobs(tier["tier_id"], store, PILOT_NOT_RUN_CODE)

    def block_pending_tier_jobs(self, tier_id: str, store, code: str = PILOT_FAILED_CODE) -> list[str]:
        affected = []
        for row in store.by_state(PENDING, RETRY):
            if (self.tier_of(row) or {}).get("tier_id") == tier_id:
                store.update(row["job_id"], state=BLOCKED, blocked_code=code)
                affected.append(row["job_id"])
        return affected
