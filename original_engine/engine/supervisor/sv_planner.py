"""Planner: turns prepared cells into jobs (reads manifests only; never imports plugin code).

Rules (PLUGIN_INTERFACE.md §4, amended by the C1 fix of researcher decision round 8, 2026-12-11):
  * a prepare job is enqueued whenever the methods directory, harness code or config fingerprint changes;
  * an ACCEPTED queue cell (accepted/<group>/<window>/ACCEPTED_PRODUCTION_RESULT.json) is NEVER recomputed, whatever
    its binding or run version: no pilot_run / run job is planned for it, and any PENDING / FAILED_RETRYABLE run-kind
    job still targeting it (e.g. from a store written before the fix, or resumed after a crash) is BLOCKED
    ``ACCEPTED_CELL_NEVER_RECOMPUTED``;
  * the group's pilot is the window named by the pilot_selection of its pending manifests (chosen at prepare: an
    accepted pilot with an identical contract is reused, else the first unaccepted gate-passing annual window, else a
    rolling / pooled one; always a window WITH a queue row - a pilot-only cell is never planned as a pilot). The pilot cell gets pilot_run_1 + pilot_run_2 + accept; its accept also writes the window's
    production result (no second compute);
  * production windows are enqueued (run + accept) only after that pilot is accepted for its exact binding AND the
    window's contract hashes (method code, parameters, binding contract) equal the pilot's;
  * a group with no unaccepted MANIFEST window plans nothing (NO_NEW_WORK);
  * pending work that cannot be validated (pilot on an already-accepted window without a matching acceptance, pilot
    without a queue row, pilot BLOCKED / missing / unreadable, inconsistent pilot selection, contract-hash mismatch, sidecar pilot network changed)
    is never released: BLOCKED_BINDING_VALIDATION (fail closed; recorded in stats, the log and the store meta, and
    re-evaluated every cycle so a corrective re-prepare releases it under a new manifest version);
  * BLOCKED cells are never re-run; older manifest versions are superseded.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import shb_bindings as bind
import shb_cells as cells
import shb_pilot_contract as contract
from shb_bindings import addendum_file_sha256
from shb_config import harness_code_paths, root as root_of
from shb_graph_sidecar import NetworkIndex, manifest_union_digest
from shb_io import GateFail, canonical_sha256, sha256_file
import shb_effective_status as m2_status
from shb_plugin import methods_dir_fingerprint
from shb_prune import prune_old_versions
from sv_store import BLOCKED, PENDING, RETRY, RUNNING, JobStore

RUN_KINDS = ("pilot_run_1", "pilot_run_2", "run")
ACCEPTED_GUARD_CODE = "ACCEPTED_CELL_NEVER_RECOMPUTED"
VALIDATION_BLOCK = "BLOCKED_BINDING_VALIDATION"
NO_NEW_WORK = "NO_NEW_WORK"
META_KEY = "c1_planner_flags"
HARNESS_DIR = Path(__file__).resolve().parents[1] / "harness"


def prepare_fingerprint(cfg: dict[str, Any]) -> str:
    extra = [HARNESS_DIR / "prepare_cells.py", HARNESS_DIR / "shb_pilot_contract.py", HARNESS_DIR / "shb_pilot_gates.py"]
    code = [[p.name, sha256_file(p)] for p in harness_code_paths() + extra]
    return canonical_sha256({"methods": methods_dir_fingerprint(Path(cfg["methods_dir"])), "code": code, "config": cfg["config_sha256"],
                             "network_manifests": manifest_union_digest(cfg), "registry_addendum": addendum_file_sha256(cfg)})


def _job_id(kind: str, method_id: str, window_id: str, version: int) -> str:
    return f"{kind}|{method_id}|{window_id}|v{version:03d}"


def is_accepted(root: Path, group: str, window_id: str) -> bool:
    return (cells.accepted_cell_dir(root, group, window_id) / cells.ACCEPTED_NAME).is_file()


def _cell_jobs(cfg: dict[str, Any], manifest: dict[str, Any], manifest_path: Path) -> list[dict[str, Any]]:
    sv = cfg["supervisor"]
    m, w, v = cells.group_of(manifest), manifest["window_id"], int(manifest["manifest_version"])
    limits = cells.effective_limits(cfg, manifest)  # P4 tier cells: validated tier cap (RSS only)
    est = manifest.get("resource_estimate", {})
    base = {"method_id": m, "window_id": w, "version": v, "manifest_path": str(manifest_path),
            "est_seconds": float(est.get("est_seconds", 0)), "est_rss_bytes": int(est.get("est_peak_rss_bytes", 0))}
    run_limits = {"wall_limit": float(limits["max_wall_seconds"]) + float(sv["wall_margin_seconds"]),
                  "rss_limit": int(limits["max_rss_bytes"])}
    accept_limits = {"wall_limit": float(sv["accept_wall_seconds"]), "rss_limit": int(sv["accept_rss_bytes"])}
    run_ids = manifest["run_ids"]
    if manifest["cell_kind"] == cells.KIND_PILOT:
        r1 = {**base, **run_limits, "job_id": _job_id("pilot_run_1", m, w, v), "kind": "pilot_run_1", "run_id": run_ids[0]}
        r2 = {**base, **run_limits, "job_id": _job_id("pilot_run_2", m, w, v), "kind": "pilot_run_2", "run_id": run_ids[1]}
        acc = {**base, **accept_limits, "job_id": _job_id("accept", m, w, v), "kind": "accept", "depends_on": [r1["job_id"], r2["job_id"]]}
        return [r1, r2, acc]
    run = {**base, **run_limits, "job_id": _job_id("run", m, w, v), "kind": "run", "run_id": run_ids[0]}
    acc = {**base, **accept_limits, "job_id": _job_id("accept", m, w, v), "kind": "accept", "depends_on": [run["job_id"]]}
    return [run, acc]


def _safe_cell_jobs(cfg: dict[str, Any], manifest: dict[str, Any], manifest_path: Path,
                    log: Callable[..., None]) -> list[dict[str, Any]]:
    """One cell's jobs; a cell whose limits cannot be validated (e.g. a tier record that no longer matches the
    configured tier) is skipped and logged, never aborting the plan for every other cell."""
    try:
        ok, code = m2_status.binding_status(cfg, manifest)
        if not ok:  # M2 round 10 item 5: prepared under another adjudication version -> never released
            log("CELL_PLAN_SKIPPED", manifest=str(manifest_path), code=code,
                error="M2 effective-status view changed since prepare; re-prepare required")
            return []
        return _cell_jobs(cfg, manifest, manifest_path)
    except GateFail as exc:
        log("CELL_PLAN_SKIPPED", manifest=str(manifest_path), code=exc.code, error=str(exc))
        return []


def block_accepted_cell_jobs(root: Path, store: JobStore, log: Callable[..., None]) -> list[str]:
    """Rule 1: a queued run-kind job whose cell is already ACCEPTED never runs (BLOCKED, never retried)."""
    affected = []
    for job in store.by_state(PENDING, RETRY):
        if job["kind"] in RUN_KINDS and is_accepted(root, job["method_id"], job["window_id"]):
            store.update(job["job_id"], state=BLOCKED, blocked_code=ACCEPTED_GUARD_CODE)
            log("ACCEPTED_CELL_JOB_BLOCKED", job_id=job["job_id"], code=ACCEPTED_GUARD_CODE, where="planner")
            affected.append(job["job_id"])
    return affected


class _Plan:
    """State of one planning pass."""

    def __init__(self, cfg: dict[str, Any], store: JobStore, log: Callable[..., None], wait_for_prepare: bool) -> None:
        self.cfg, self.store, self.log, self.wait = cfg, store, log, wait_for_prepare
        self.root = root_of(cfg)
        self.stats: dict[str, Any] = {"new_jobs": 0, "methods_pilot_pending": 0, "methods_pilot_accepted": 0,
                                      "cells_blocked_at_prepare": 0, "cells_accepted": 0, "superseded": 0,
                                      "groups_complete_pilot_skipped": 0, "no_new_work_groups": 0,
                                      "blocked_binding_validation_groups": 0, "blocked_binding_validation_cells": 0,
                                      "accepted_cell_jobs_blocked": 0, "pilots_reused_accepted": 0}
        self.no_new_work: list[str] = []
        self.validation: list[dict[str, str]] = []
        self.pilot_plan: list[dict[str, Any]] = []
        self._index: NetworkIndex | GateFail | OSError | None = None

    # -- helpers ------------------------------------------------------------------------------------------------
    def index(self) -> NetworkIndex:
        if self._index is None:
            try:
                self._index = NetworkIndex(self.cfg)
            except (GateFail, OSError, ValueError) as exc:
                self._index = exc if isinstance(exc, (GateFail, OSError)) else OSError(str(exc))
        if isinstance(self._index, (GateFail, OSError)):
            raise self._index
        return self._index

    def enqueue(self, jobs: list[dict[str, Any]]) -> None:
        for job in jobs:
            if self.store.add(job):
                self.stats["new_jobs"] += 1
                self.log("JOB_ENQUEUED", job_id=job["job_id"])

    def flag_no_new_work(self, group: str) -> None:
        self.stats["no_new_work_groups"] += 1
        self.stats["groups_complete_pilot_skipped"] += 1  # pre-fix stats key kept (same meaning)
        self.no_new_work.append(group)

    def flag_validation(self, group: str, windows: list[str], reason: str) -> None:
        self.stats["blocked_binding_validation_groups"] += 1
        self.stats["blocked_binding_validation_cells"] += len(windows)
        self.validation.extend({"cell_group": group, "window_id": w, "status": VALIDATION_BLOCK, "reason": reason}
                               for w in sorted(windows))

    def pilot_network_reason(self, pilot: dict[str, Any]) -> str | None:
        """Sidecar lane: the pilot window's network input must still be the latest PASS network (P0 graph: frozen)."""
        try:
            if not bind.is_sidecar(bind.lane_by_id(self.cfg, pilot.get("lane_id"))):
                return None
            # V3.4: a bound input network (input_layer_binding) is looked up under its own index key
            key = (pilot.get("input_layer_binding") or {}).get("input_network_key") or cells.layer_of(pilot)
            row = self.index().pass_row(key, pilot["window_id"])
        except (GateFail, OSError) as exc:
            return f"PILOT_NETWORK_UNVERIFIABLE:{getattr(exc, 'code', type(exc).__name__)}"
        if row is None:
            return "PILOT_NETWORK_NOT_PASS"
        if (row.get("network_fingerprint_sha256") != pilot.get("network_fingerprint_sha256")
                or row.get("receipt_sha256") != (pilot.get("network_binding") or {}).get("receipt_sha256")):
            return "PILOT_NETWORK_INPUT_CHANGED"
        return None

    # -- one group ----------------------------------------------------------------------------------------------
    def group(self, group: str, windows: dict[str, tuple[int, Path, str]]) -> None:
        pending: dict[str, tuple[Path, dict[str, Any]]] = {}
        unreadable: list[str] = []
        for window_id, (_version, vdir, kind) in sorted(windows.items()):
            if is_accepted(self.root, group, window_id):
                self.stats["cells_accepted"] += 1
                continue
            if kind != "MANIFEST":
                continue
            try:
                pending[window_id] = (vdir / cells.MANIFEST_NAME, cells.load_manifest(vdir / cells.MANIFEST_NAME))
            except (GateFail, OSError, ValueError) as exc:
                self.log("MANIFEST_UNREADABLE", path=str(vdir), error=str(exc))
                unreadable.append(window_id)
        if unreadable:
            self.flag_validation(group, unreadable, "MANIFEST_UNREADABLE")
        prod = {w: x for w, x in pending.items() if x[1]["cell_kind"] != cells.KIND_PILOT}
        row_pilots = {w: x for w, x in pending.items()
                      if x[1]["cell_kind"] == cells.KIND_PILOT and x[1]["queue_binding"].get("queue_row_present")}
        if not prod and not row_pilots:
            self.flag_no_new_work(group)  # pilot-only cells (no queue row) are no work by themselves
            return
        selected = {cells.pilot_window_of(m, self.cfg["pilot_window"]) for _p, m in prod.values()}
        selected |= {cells.pilot_window_of(m, self.cfg["pilot_window"]) for _p, m in row_pilots.values()}
        work = sorted(set(prod) | set(row_pilots))
        if len(selected) != 1:
            self.flag_validation(group, work, "PILOT_SELECTION_INCONSISTENT:" + ",".join(sorted(selected)))
            return
        pilot_window = selected.pop()
        found = self.pilot_of(group, windows, pilot_window, work)
        if found is None:
            return
        pilot_path, pilot = found
        if not pilot["queue_binding"].get("queue_row_present"):
            # R2: a pilot-only window (no queue row) is never a pilot; its acceptance cannot become a production result
            if prod:
                self.flag_validation(group, sorted(prod), "PILOT_WINDOW_WITHOUT_QUEUE_ROW")
            else:
                self.flag_no_new_work(group)
            return
        pilot_is_accepted_cell = is_accepted(self.root, group, pilot_window)
        try:
            pilot_ok = cells.pilot_accepted(self.root, pilot) is not None
        except (GateFail, OSError, ValueError) as exc:
            self.log("PILOT_RECORD_UNREADABLE", cell_group=group, error=str(exc))
            self.flag_validation(group, work, "PILOT_RECORD_UNREADABLE")
            return
        if not pilot_ok and pilot_is_accepted_cell:
            # rule 1: the pilot sits on an ACCEPTED queue cell whose current binding has no pilot acceptance; it is
            # never recomputed. Only a re-prepare (new pilot on an unaccepted window, or reuse of an identical-contract
            # acceptance) can validate the pending windows.
            self.flag_validation(group, work, "PILOT_WINDOW_ALREADY_ACCEPTED_NO_RECOMPUTE")
            return
        reason = self.pilot_network_reason(pilot)
        if reason:
            self.flag_validation(group, work, reason)
            return
        matching, mismatched = [], {}
        for window_id, (path, manifest) in sorted(prod.items()):
            diff = contract.contract_mismatch(manifest, pilot)
            if diff:
                mismatched[window_id] = "CONTRACT_HASH_MISMATCH:" + "+".join(diff)
            else:
                matching.append((window_id, path, manifest))
        for window_id, why in sorted(mismatched.items()):
            self.flag_validation(group, [window_id], why)
        record = {"cell_group": group, "pilot_window": pilot_window, "pilot_version": pilot.get("manifest_version"),
                  "pilot_window_accepted_cell": pilot_is_accepted_cell, "pilot_accepted": pilot_ok,
                  "pilot_contract": contract.contract_report(pilot), "production_windows_ready": [w for w, _p, _m in matching]}
        if not pilot_ok:
            self.stats["methods_pilot_pending"] += 1
            self.pilot_plan.append({**record, "action": "PILOT_JOBS"})
            self.enqueue(_safe_cell_jobs(self.cfg, pilot, pilot_path, self.log))
            return
        self.stats["methods_pilot_accepted"] += 1
        if pilot_is_accepted_cell:
            self.stats["pilots_reused_accepted"] += 1
        self.pilot_plan.append({**record, "action": "PRODUCTION_JOBS" if matching else "NONE"})
        for window_id, path, manifest in matching:
            self.enqueue(_safe_cell_jobs(self.cfg, manifest, path, self.log))
            if not self.wait:
                continue  # dry-run planning: no pruning side effects
            try:
                prune_old_versions(self.cfg, group, window_id)
            except OSError as exc:
                self.log("PRUNE_FAILED", cell_group=group, window_id=window_id, error=str(exc))

    def pilot_of(self, group: str, windows: dict[str, tuple[int, Path, str]], pilot_window: str,
                 work: list[str]) -> tuple[Path, dict[str, Any]] | None:
        if pilot_window not in windows:
            self.flag_validation(group, work, "PILOT_CELL_NOT_PREPARED")
            return None
        _version, vdir, kind = windows[pilot_window]
        if kind != "MANIFEST":
            self.flag_validation(group, work, "PILOT_BLOCKED_AT_PREPARE")
            return None
        path = vdir / cells.MANIFEST_NAME
        try:
            manifest = cells.load_manifest(path)
        except (GateFail, OSError, ValueError) as exc:
            self.log("MANIFEST_UNREADABLE", path=str(vdir), error=str(exc))
            self.flag_validation(group, work, "PILOT_MANIFEST_UNREADABLE")
            return None
        if manifest["cell_kind"] != cells.KIND_PILOT or cells.pilot_window_of(manifest, self.cfg["pilot_window"]) != pilot_window:
            self.flag_validation(group, work, "PILOT_WINDOW_MANIFEST_NOT_PILOT")
            return None
        return path, manifest

    # -- reporting ----------------------------------------------------------------------------------------------
    def record_flags(self) -> None:
        """Log NO_NEW_WORK / BLOCKED_BINDING_VALIDATION whenever the flagged set changes; keep the latest in the meta."""
        current = {"no_new_work_groups": sorted(self.no_new_work),
                   "blocked_binding_validation": sorted(self.validation, key=lambda r: (r["cell_group"], r["window_id"]))}
        previous = self.store.get_meta(META_KEY, {}) or {}
        if current["no_new_work_groups"] != previous.get("no_new_work_groups", []):
            self.log(NO_NEW_WORK, groups=len(current["no_new_work_groups"]), cell_groups=current["no_new_work_groups"])
        if current["blocked_binding_validation"] != previous.get("blocked_binding_validation", []):
            self.log(VALIDATION_BLOCK, cells=len(current["blocked_binding_validation"]),
                     detail=current["blocked_binding_validation"])
        if current != previous:
            self.store.set_meta(META_KEY, current)


def plan(cfg: dict[str, Any], store: JobStore, log: Callable[..., None], wait_for_prepare: bool = True) -> dict[str, Any]:
    root = root_of(cfg)
    sv = cfg["supervisor"]
    state = _Plan(cfg, store, log, wait_for_prepare)
    stats = state.stats
    stats["accepted_cell_jobs_blocked"] = len(block_accepted_cell_jobs(root, store, log))
    fp = prepare_fingerprint(cfg)
    prep_id = f"prepare|{fp[:16]}"
    if store.add({"job_id": prep_id, "kind": "prepare", "wall_limit": float(sv["prepare_wall_seconds"]),
                  "rss_limit": int(sv["prepare_rss_bytes"])}):
        stats["new_jobs"] += 1
        log("JOB_ENQUEUED", job_id=prep_id, reason="methods/code/config fingerprint")
    if wait_for_prepare and any(j["kind"] == "prepare" for j in store.by_state(PENDING, RUNNING, RETRY)):
        stats["waiting_for_prepare"] = True
        return stats

    by_group: dict[str, dict[str, tuple[int, Path, str]]] = {}
    for group, window_id in cells.iter_cells(root):
        latest = cells.latest_complete(root, group, window_id)
        if latest is not None:
            by_group.setdefault(group, {})[window_id] = latest
    for group, windows in sorted(by_group.items()):
        stats["cells_blocked_at_prepare"] += sum(1 for (_, _, k) in windows.values() if k == "BLOCKED")
        for window_id, (version, _vdir, _kind) in windows.items():
            # jobs of older manifest versions never run (even if the newest version is BLOCKED or not yet piloted)
            stats["superseded"] += len(store.supersede(group, window_id, version))
        state.group(group, windows)
    state.record_flags()
    stats["pilot_plan"] = state.pilot_plan if not wait_for_prepare else len(state.pilot_plan)
    return stats


def blocked_cells_summary(root: Path) -> list[dict[str, Any]]:
    out = []
    for method_id, window_id in cells.iter_cells(root):
        latest = cells.latest_complete(root, method_id, window_id)
        if latest and latest[2] == "BLOCKED":
            try:
                from shb_io import read_json  # noqa: PLC0415

                record = read_json(latest[1] / cells.BLOCKED_NAME)
                out.append({"method_id": method_id, "window_id": window_id, "status": record.get("status"), "codes": record.get("codes")})
            except (OSError, ValueError):
                out.append({"method_id": method_id, "window_id": window_id, "status": "UNREADABLE"})
    return out


__all__ = ["plan", "prepare_fingerprint", "blocked_cells_summary", "block_accepted_cell_jobs", "is_accepted", "BLOCKED",
           "ACCEPTED_GUARD_CODE", "VALIDATION_BLOCK", "NO_NEW_WORK", "RUN_KINDS"]
