"""Operator action: release tier jobs BLOCKED only for lack of a safe system-RAM margin (P4).

Jobs whose blocked_code starts with ``BLOCKED_RESOURCE:SYSTEM_MARGIN`` (a tier job that could not start, or was
stopped by the supervisor because system RAM fell below the margin, and the tier jobs parked behind it) return to
PENDING, together with the jobs that became ``DEPENDENCY_BLOCKED`` only because of them (their accept jobs).
Nothing else is touched: oracle / gate / resource-exceeded / TIER_PILOT_FAILED blocks stay blocked.

``--reset-tier-pilot TIER_ID`` (explicit researcher/operator decision) additionally archives the persisted tier-pilot
state (renamed, never deleted) and releases that tier's TIER_PILOT_FAILED jobs, so a fresh tier pilot is selected.
Refuses while the supervisor is running (stop it first, then start it). Every release is logged to
S/logs/supervisor.jsonl and receipted under S/logs/job_receipts.

Usage: python -B requeue_margin_blocked.py [--config cfg.json] [--dry-run] [--reset-tier-pilot TIER_ID]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _p in (str(HERE), str(HERE.parent / "harness")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shb_config import load_config, root as root_of  # noqa: E402
from shb_io import append_jsonl, utc_now, write_once_json  # noqa: E402
import sv_proc as proc  # noqa: E402
from sv_store import BLOCKED, PENDING, JobStore  # noqa: E402

PREFIX = "BLOCKED_RESOURCE:SYSTEM_MARGIN"
PILOT_FAILED = "TIER_PILOT_FAILED"
DEP_PREFIX = "DEPENDENCY_BLOCKED:"


def releasable(blocked: list[dict], reset_pilot_failed: bool) -> list[dict]:
    """Margin blocks (+ TIER_PILOT_FAILED when resetting) and, transitively, the jobs blocked only by them."""
    def primary(code: str) -> bool:
        return code.startswith(PREFIX) or (reset_pilot_failed and code == PILOT_FAILED)

    chosen = {r["job_id"]: r for r in blocked if primary(r["blocked_code"] or "")}
    changed = True
    while changed:
        changed = False
        for r in blocked:
            code = r["blocked_code"] or ""
            if r["job_id"] not in chosen and code.startswith(DEP_PREFIX) and code[len(DEP_PREFIX):] in chosen:
                chosen[r["job_id"]] = r
                changed = True
    return list(chosen.values())


def supervisor_running(state: Path) -> bool:
    lock = state / "supervisor.lock"
    if not lock.is_file():
        return False
    try:
        holder = json.loads(lock.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True  # unreadable lock: be conservative
    return proc.pid_matches(holder.get("pid"), holder.get("create_time"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--reset-tier-pilot", metavar="TIER_ID")
    args = ap.parse_args(argv)
    cfg = load_config(args.config)
    root = root_of(cfg)
    state = root / "state"
    if supervisor_running(state):
        print("REFUSED: supervisor is running; stop it first (stop_supervisor.ps1 -Wait 120)")
        return 3
    store = JobStore(state / "queue.sqlite")
    try:
        reset = args.reset_tier_pilot
        pilot_file = state / f"TIER_PILOT_{reset}.json" if reset else None
        if reset and not any(t.get("tier_id") == reset for t in cfg.get("resource_tiers") or []):
            print(f"REFUSED: tier {reset!r} is not configured")
            return 2
        rows = releasable(store.by_state(BLOCKED), bool(reset))
        print(json.dumps({"releasable": [r["job_id"] for r in rows], "reset_tier_pilot": reset,
                          "pilot_state_file": str(pilot_file) if pilot_file and pilot_file.is_file() else None,
                          "dry_run": args.dry_run}, indent=1))
        if args.dry_run or (not rows and not (pilot_file and pilot_file.is_file())):
            return 0
        stamp = int(time.time() * 1000)
        archived = None
        if pilot_file is not None and pilot_file.is_file():
            archived = pilot_file.with_name(f"{pilot_file.stem}.reset-{stamp}.json")
            pilot_file.replace(archived)
        for r in rows:
            store.update(r["job_id"], state=PENDING, blocked_code=None, next_eligible=0)
        record = {"schema": "shb-offline-margin-requeue/1", "utc": utc_now(), "released": [r["job_id"] for r in rows],
                  "previous_codes": {r["job_id"]: r["blocked_code"] for r in rows}, "reset_tier_pilot": reset,
                  "archived_pilot_state": str(archived) if archived else None}
        write_once_json(root / "logs" / "job_receipts" / f"MARGIN_REQUEUE_{stamp}.json", record)
        append_jsonl(root / "logs" / "supervisor.jsonl", {"ts": utc_now(), "event": "MARGIN_BLOCKS_REQUEUED", "count": len(rows),
                                                                "reset_tier_pilot": reset})
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
