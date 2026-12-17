"""Additive queue snapshot: S\\evidence\\UPDATED_RUN_QUEUE_OFFLINE_<UTCstamp>_<rows>.csv (+ _RECEIPT.json).

Rows are copied from the frozen P1 V3C queue (SHA-256 pinned; never modified). Four columns are appended:
status_after_offline, offline_accepted_result_path, offline_accepted_result_sha256, offline_plugin_sha256.
Only lane rows that were BLOCKED after P1 and have a valid S\\accepted record change status; the 50 P0/P1
ACCEPTED_PRODUCTION_RESULT rows and the 275 REUSE_ACCEPTED rows are carried over unchanged and not recounted.

Usage: python -B queue_snapshot.py [--config cfg.json]
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shb_io import EXIT_PASS, GateFail, classify_exception, emit, install_offline_guard, read_json, sha256_file, utc_now, utc_stamp, write_once_bytes, write_once_json  # noqa: E402

install_offline_guard()

import shb_bindings as bind  # noqa: E402
import shb_cells as cells  # noqa: E402
from shb_config import ensure_under_root, evidence_dir, load_config, root  # noqa: E402

NEW_COLUMNS = ["status_after_offline", "offline_accepted_result_path", "offline_accepted_result_sha256", "offline_plugin_sha256"]


def collect_accepted(cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    base = root(cfg) / "accepted"
    found: dict[str, dict[str, Any]] = {}
    if not base.is_dir():
        return found
    for path in sorted(base.glob(f"*/*/{cells.ACCEPTED_NAME}")):
        record = read_json(path)
        if record.get("status") != "ACCEPTED_PRODUCTION_RESULT" or not record.get("queue_cell_id"):
            raise GateFail("ACCEPTED_RECORD_INVALID", str(path))
        for output in record.get("accepted_outputs", []):
            if sha256_file(output["path"]) != output["sha256"]:
                raise GateFail("ACCEPTED_OUTPUT_SHA256_MISMATCH", output["path"])
        qid = record["queue_cell_id"]
        if qid in found:
            raise GateFail("DUPLICATE_ACCEPTED_QUEUE_CELL", qid)
        found[qid] = {"path": str(path), "sha256": sha256_file(path), "plugin_sha256": record.get("plugin_sha256", ""),
                      "method_id": record["method_id"], "window_id": record["window_id"],
                      "lane_id": record.get("lane_id") or bind.DEFAULT_LANE_ID,
                      "network_layer": record.get("network_layer") or cells.DEFAULT_LAYER}
    return found


def write_snapshot(cfg: dict[str, Any]) -> dict[str, Any]:
    rows, queue_sha = bind.load_queue(cfg)
    if not rows:
        raise GateFail("SOURCE_QUEUE_EMPTY")
    accepted = collect_accepted(cfg)
    by_id = {row[bind.QUEUE_ID_FIELD]: row for row in rows}
    for qid, rec in accepted.items():
        row = by_id.get(qid)
        if row is None:
            raise GateFail("ACCEPTED_QUEUE_CELL_NOT_IN_QUEUE", qid)
        if row.get("status_after_p1") != "BLOCKED":  # ACCEPTED / REUSE rows are never touched
            raise GateFail("ACCEPTED_QUEUE_CELL_NOT_BLOCKED_UPSTREAM", qid)
        bind.verify_lane_row(cfg, row, rec["method_id"], rec["window_id"], rec["lane_id"], rec["network_layer"],
                             existing_acceptance=True)
    columns = list(rows[0].keys()) + NEW_COLUMNS
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    before, after = Counter(), Counter()
    for row in rows:
        rec = accepted.get(row[bind.QUEUE_ID_FIELD])
        status = "ACCEPTED_PRODUCTION_RESULT" if rec else row.get("status_after_p1", "")
        before[row.get("status_after_p1", "")] += 1
        after[status] += 1
        writer.writerow({**row, "status_after_offline": status,
                         "offline_accepted_result_path": rec["path"] if rec else "",
                         "offline_accepted_result_sha256": rec["sha256"] if rec else "",
                         "offline_plugin_sha256": rec["plugin_sha256"] if rec else ""})
    preserved_accepted = before.get("ACCEPTED_PRODUCTION_RESULT", 0)
    if after.get("ACCEPTED_PRODUCTION_RESULT", 0) != preserved_accepted + len(accepted):
        raise GateFail("SNAPSHOT_ACCEPTED_COUNT_INCONSISTENT")
    if after.get("REUSE_ACCEPTED", 0) != before.get("REUSE_ACCEPTED", 0):
        raise GateFail("SNAPSHOT_REUSE_COUNT_CHANGED")
    stamp = utc_stamp()
    csv_path = ensure_under_root(cfg, evidence_dir(cfg) / f"UPDATED_RUN_QUEUE_OFFLINE_{stamp}_{len(rows)}.csv")
    write_once_bytes(csv_path, out.getvalue().encode("utf-8"))
    receipt = {
        "schema": "shb-offline-queue-snapshot-receipt/1",
        "status": "PASS_ADDITIVE_QUEUE_SNAPSHOT",
        "created_utc": utc_now(),
        "source_queue_path": str(cfg["queue_path"]),
        "source_queue_sha256": queue_sha,
        "source_queue_modified": False,
        "snapshot_path": str(csv_path),
        "snapshot_sha256": sha256_file(csv_path),
        "row_count": len(rows),
        "status_counts_after_p1": dict(sorted(before.items())),
        "status_counts_after_offline": dict(sorted(after.items())),
        "p0_p1_accepted_preserved_not_recounted": preserved_accepted,
        "historical_reuse_preserved_not_recounted": before.get("REUSE_ACCEPTED", 0),
        "new_offline_acceptances": len(accepted),
        "new_offline_acceptances_by_layer": dict(sorted(Counter(rec["network_layer"] for rec in accepted.values()).items())),
    }
    write_once_json(ensure_under_root(cfg, csv_path.with_name(csv_path.stem + "_RECEIPT.json")), receipt)
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write an additive offline queue snapshot.")
    parser.add_argument("--config")
    args = parser.parse_args(argv)
    try:
        emit(write_snapshot(load_config(args.config)))
        return EXIT_PASS
    except Exception as exc:  # noqa: BLE001
        code, status, reason = classify_exception(exc)
        emit({"status": status, "code": reason, "message": str(exc)[:2000]})
        return code


if __name__ == "__main__":
    raise SystemExit(main())
