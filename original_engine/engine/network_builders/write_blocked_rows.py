"""Append BLOCKED_* manifest rows (idempotent) for every window of a layer. Writes no receipt.

Usage: python -B write_blocked_rows.py --layer citation_directed --graph-type one_mode_directed \
           --status BLOCKED_DEFINITION_NOT_FROZEN:citation_window_boundary
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netcommon as nc  # noqa: E402

ALLOWED_PREFIXES = ("BLOCKED_DEFINITION_NOT_FROZEN:", "BLOCKED_INPUT:", "BLOCKED_RESOURCE:")
GRAPH_TYPES = ("one_mode_undirected", "two_mode", "one_mode_directed")


def write_rows(layer: str, graph_type: str, status: str) -> dict:
    if not status.startswith(ALLOWED_PREFIXES) or len(status.split(":", 1)[1]) == 0:
        raise ValueError(f"status must start with one of {ALLOWED_PREFIXES} and carry a reason")
    if graph_type not in GRAPH_TYPES:
        raise ValueError(f"unknown graph_type {graph_type}")
    if "," in status or "\n" in status:
        raise ValueError("status must not contain commas or newlines")
    fps = nc.load_cohort_fingerprints()
    written = 0
    for window_id in nc.WINDOWS:
        if (nc.NETWORKS / layer / window_id / "NETWORK_RECEIPT.json").exists():
            raise RuntimeError(f"receipt exists for blocked layer {layer}/{window_id}; refusing")
        written += nc.append_blocked_once(layer, window_id, graph_type, status, fps[window_id]["sorted_patent_id_sha256"])
    return {"layer": layer, "status": status, "rows_appended": written, "windows": len(nc.WINDOWS)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--layer", required=True)
    ap.add_argument("--graph-type", required=True)
    ap.add_argument("--status", required=True)
    a = ap.parse_args()
    print(json.dumps(write_rows(a.layer, a.graph_type, a.status)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
