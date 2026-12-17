"""Explicit pilot-candidate gates (audit C1, researcher decision rounds 8 + 10, coordinator ruling R2).

A window is a pilot candidate only if EVERY gate below passes; row existence alone is never enough:

  QUEUE_ROW          the window holds exactly one admitted lane queue row (no pilot-only window, no duplicate rows)
  NOT_ACCEPTED       no offline ACCEPTED_PRODUCTION_RESULT, no upstream (P0/P1) acceptance path on the row
  NOT_REUSE          no raw status field says REUSE_ACCEPTED / ACCEPTED_PRODUCTION_RESULT / NOT_APPLICABLE
  EFFECTIVE_STATUS   the row is admitted by the configured lane (raw status BLOCKED + blocking gates); when the M2
                     module ``shb_effective_status`` is deployed its row verdict must be PASS as well (fail closed on
                     any M2 artefact defect)
  DOMAIN             sidecar lane: the window's network is the latest PASS network (method x layer domain is checked
                     per group before selection; the plugin domain check runs in prepare_cell -> BLOCKED_DOMAIN makes
                     the selection move to the next window)
  RESOURCE           the bounded resource preflight of prepare_cell (incl. the resource tier) must PASS, and runtime
                     evidence must not refute it: a RESOURCE_EXCEEDED failure receipt recorded under a cap at least as
                     large as the largest cap this cell can get now (default cap or the layer's tier cap) blocks
                       - the failed window itself, and
                       - every other window of the same cell group whose estimated peak RSS is not strictly smaller
                         than the estimate that was already proven to exceed the cap.
                     Each runtime failure adds evidence and evidence only lapses when the cap is raised, so retrying
                     terminates (no loop; round 6 rule 7: RAM-blocked work must re-pass the resource gate, never be
                     re-queued blindly).

Pure helpers plus read-only scans of ``attempts/`` and ``cells/``; nothing here writes.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

import shb_bindings as bind
import shb_cells as cells
from shb_config import root as root_of
from shb_io import GateFail, read_json

FINAL_RAW_STATUSES = frozenset({"ACCEPTED_PRODUCTION_RESULT", "REUSE_ACCEPTED", "NOT_APPLICABLE", "NOT_APPLICABLE_DOMAIN",
                                "ACCEPTED_VIA_EXTENSION"})
RAW_STATUS_FIELDS = ("status", "status_after_p1", "status_after_offline")
ACCEPTED_PATH_FIELDS = ("p1_accepted_result_path", "offline_accepted_result_path")
RUNTIME_RESOURCE_STATUS = "RESOURCE_EXCEEDED"
RUNTIME_BLOCK_STATUS = "BLOCKED_RESOURCE_RUNTIME_EVIDENCE"

try:  # M2 effective queue view (V3.3); absent in a C1-only deployment -> raw lane status is the effective status
    import shb_effective_status as _m2
except ImportError:  # pragma: no cover - depends on the deployed harness
    _m2 = None


def m2_deployed() -> bool:
    return _m2 is not None


def row_gate(cfg: dict[str, Any], group: dict[str, Any], window_id: str) -> str | None:
    """First failing queue-row gate (QUEUE_ROW, NOT_REUSE, NOT_ACCEPTED, EFFECTIVE_STATUS) for ``window_id``, else None."""
    if window_id in group["duplicates"]:
        return "QUEUE_ROW_NOT_UNIQUE"
    entry = group["rows"].get(window_id)
    if entry is None or entry[0] is None:
        return "NO_QUEUE_ROW"
    row = entry[0]
    for field in RAW_STATUS_FIELDS:
        value = row.get(field, "")
        if value in FINAL_RAW_STATUSES:
            return f"RAW_STATUS_FINAL:{field}={value}"  # accepted / reuse / not-applicable rows are never computed
    for field in ACCEPTED_PATH_FIELDS:
        if row.get(field):
            return f"ROW_ALREADY_ACCEPTED:{field}"
    lane = bind.lane_of(cfg, row)
    if lane is None or lane["lane_id"] != group["lane"]["lane_id"]:
        return "EFFECTIVE_STATUS_NOT_IN_LANE"
    if _m2 is not None:
        try:
            ok, code = _m2.row_verdict(cfg, row)
        except GateFail as exc:  # pinned M2 artefacts absent / changed -> fail closed
            return f"EFFECTIVE_STATUS_M2_UNVERIFIABLE:{exc.code}"
        if not ok:
            return f"EFFECTIVE_STATUS_{code}"
    return None


ROW_GATE_PREFIXES = ("NO_QUEUE_ROW", "QUEUE_ROW_NOT_UNIQUE", "RAW_STATUS_FINAL", "ROW_ALREADY_ACCEPTED", "EFFECTIVE_STATUS")


def is_row_gate_code(code: str | None) -> bool:
    """True for a failing queue-row gate (the row is no work at all); False for None, ALREADY_ACCEPTED, DOMAIN_*."""
    return bool(code) and code.startswith(ROW_GATE_PREFIXES)


def candidate_gate(cfg: dict[str, Any], gid: str, group: dict[str, Any], window_id: str, index,
                   accepted: Callable[[str, str], bool]) -> str | None:
    """First failing pre-prepare gate for a pilot candidate, else None (RESOURCE / plugin DOMAIN follow in prepare_cell)."""
    if accepted(gid, window_id):
        return "ALREADY_ACCEPTED"
    code = row_gate(cfg, group, window_id)
    if code:
        return code
    if bind.is_sidecar(group["lane"]) and index.pass_row(group.get("input_key") or group["layer"], window_id) is None:
        return "DOMAIN_NETWORK_NOT_PASS"
    return None


# -- runtime resource evidence ---------------------------------------------------------------------------------

def _manifest_of_failure(root_dir: Path, failure: dict[str, Any]) -> dict[str, Any] | None:
    path = Path(str(failure.get("manifest_path") or ""))
    cells_root = (root_dir / "cells").resolve()
    try:
        resolved = path.resolve()
        if cells_root not in resolved.parents or not resolved.is_file():
            return None
        return read_json(resolved)
    except (OSError, ValueError):
        return None


SUPERVISOR_RESOURCE_CODES = ("RESOURCE_EXCEEDED", "SUPERVISOR_RSS_LIMIT")


def _evidence_item(root_dir: Path, window_id: str, run_id: str, source: Path, failure: dict[str, Any]) -> dict[str, Any]:
    manifest = _manifest_of_failure(root_dir, failure)
    estimate = cap = None
    if manifest is not None:
        estimate = (manifest.get("resource_estimate") or {}).get("est_peak_rss_bytes")
        limits = manifest.get("effective_resource_limits") or manifest.get("resource_limits") or {}
        cap = limits.get("max_rss_bytes")
    return {"window_id": window_id, "run_id": run_id, "receipt": str(source),
            "message": str(failure.get("message") or failure.get("blocked_code") or "")[:200],
            "est_peak_rss_bytes": int(estimate) if estimate is not None else None,
            "cap_bytes": int(cap) if cap is not None else None}


def runtime_evidence(cfg: dict[str, Any], gid: str) -> list[dict[str, Any]]:
    """Every runtime RSS failure of the group (any window, version, run): harness FAILURE_RECEIPT status
    RESOURCE_EXCEEDED, or a supervisor job receipt BLOCKED with RESOURCE_EXCEEDED / SUPERVISOR_RSS_LIMIT (a kill by
    the supervisor's own RSS sampling may leave no harness receipt). Each item: window, run, cap, estimate."""
    root_dir = root_of(cfg)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    base = root_dir / "attempts" / gid
    for failure_path in sorted(base.glob("*/*/FAILURE_RECEIPT_*.json")) if base.is_dir() else []:
        try:
            failure = read_json(failure_path)
        except (OSError, ValueError):
            continue
        if failure.get("status") == RUNTIME_RESOURCE_STATUS:
            attempt = failure_path.parent
            out.setdefault((attempt.parent.name, attempt.name),
                           _evidence_item(root_dir, attempt.parent.name, attempt.name, failure_path, failure))
    receipts = root_dir / "logs" / "job_receipts"
    for path in sorted(receipts.glob("*.json")) if receipts.is_dir() else []:
        try:
            record = read_json(path)
        except (OSError, ValueError):
            continue
        if (record.get("method_id") != gid or record.get("outcome_state") != "BLOCKED" or not record.get("run_id")
                or not str(record.get("blocked_code") or "").startswith(SUPERVISOR_RESOURCE_CODES)):
            continue
        out.setdefault((str(record.get("window_id")), str(record["run_id"])),
                       _evidence_item(root_dir, str(record.get("window_id")), str(record["run_id"]), path, record))
    return [out[k] for k in sorted(out)]


def max_cap_now(cfg: dict[str, Any], layer: str) -> int:
    """Largest RSS cap a cell of ``layer`` can run under now: the default cap or the layer's resource tier cap."""
    cap = int(cfg["caps"]["max_rss_bytes"])
    tier = cells.tier_for_layer(cfg, layer)
    return max(cap, int(tier["max_rss_bytes"])) if tier else cap


def runtime_block(evidence: list[dict[str, Any]], window_id: str, est_peak_rss: int | None, cap_now: int) -> str | None:
    """Code if runtime evidence refutes running ``window_id`` under ``cap_now``, else None.

    Evidence counts only if it was recorded under a cap >= cap_now (unknown cap: counts, fail closed). Same window:
    always blocks. Other window: blocks when the estimate is unknown-evidence (fail closed) or the candidate's estimate
    is not strictly below the estimate that already exceeded the cap; unknown candidate estimate (pre-prepare check):
    only the same-window rule applies, the estimate rule follows in prepare_cell."""
    for item in evidence:
        if item["cap_bytes"] is not None and item["cap_bytes"] < cap_now:
            continue  # cap raised since: the failure no longer predicts this run
        if item["window_id"] == window_id:
            return f"{RUNTIME_BLOCK_STATUS}:SAME_WINDOW:{item['window_id']}/{item['run_id']}:cap={item['cap_bytes']}"
        if est_peak_rss is None:
            continue
        failed_est = item["est_peak_rss_bytes"]
        if failed_est is None or int(est_peak_rss) >= int(failed_est):
            return (f"{RUNTIME_BLOCK_STATUS}:EST_NOT_BELOW_FAILED:{item['window_id']}/{item['run_id']}:"
                    f"est={est_peak_rss},failed_est={failed_est},cap={item['cap_bytes']}")
    return None
