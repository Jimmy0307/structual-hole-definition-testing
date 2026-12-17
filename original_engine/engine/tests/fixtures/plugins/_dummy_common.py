"""TEST-ONLY helper for the dummy plugins used by test_harness_* / test_supervisor_* (never placed in S\\methods).

Behaviour switches (environment variables, read at call time):
  SHB_TEST_CHUNK_SLEEP        seconds to sleep inside every compute_chunk / graph_level call
  SHB_TEST_TRANSIENT_FILE     counter file; while its count < SHB_TEST_TRANSIENT_FAILS, compute raises PermissionError
  SHB_TEST_TRANSIENT_FAILS    number of transient failures to inject
  SHB_TEST_TRY_NETWORK        if "1", compute tries to open a socket (must be blocked by the offline guard)
  SHB_TEST_ALLOC_MB           allocate and touch this many MiB, hold it 3 s (exercises the RSS cap)
"""
from __future__ import annotations

import os
import time
from pathlib import Path


def behaviour_hooks() -> None:
    delay = float(os.environ.get("SHB_TEST_CHUNK_SLEEP", "0") or 0)
    if delay:
        time.sleep(delay)
    counter = os.environ.get("SHB_TEST_TRANSIENT_FILE")
    if counter:
        path = Path(counter)
        count = int(path.read_text() or 0) if path.exists() else 0
        if count < int(os.environ.get("SHB_TEST_TRANSIENT_FAILS", "0")):
            path.write_text(str(count + 1))
            raise PermissionError(13, "injected transient sharing violation")
    alloc = int(os.environ.get("SHB_TEST_ALLOC_MB", "0") or 0)
    if alloc:
        blob = b"" * (alloc * 1024 * 1024)  # touched pages count toward the working set
        time.sleep(3)
        del blob
    if os.environ.get("SHB_TEST_TRY_NETWORK") == "1":
        import socket

        socket.create_connection(("127.0.0.1", 9), timeout=0.1)


def degree_rows(graph: dict, ego_indices) -> list[dict]:
    rows = []
    for i in ego_indices:
        d = int(graph["degree"][i])
        rows.append({
            "node_id": graph["node_ids"][i],
            "degree": d,
            "inverse_degree": (1.0 / d) if d else None,
            "undefined_reason": None if d else "ISOLATE_ZERO_DEGREE",
        })
    return rows


def degree_oracle(graph: dict, rows: list[dict], fail: bool = False) -> dict:
    counts: dict[str, int] = {node: 0 for node in graph["node_ids"]}
    for u, v in graph["edge_pairs"]:
        counts[u] += 1
        counts[v] += 1
    max_err = 0.0
    for row in rows:
        expected = counts[row["node_id"]]
        max_err = max(max_err, abs(row["degree"] - expected))
        inv = row["inverse_degree"]
        if expected == 0:
            if inv is not None:
                max_err = max(max_err, 1.0)
        else:
            max_err = max(max_err, abs(inv - 1.0 / expected))
    if fail:
        max_err = max(max_err, 1.0)
    return {"status": "PASS" if max_err <= 1e-12 else "FAIL", "checked_units": len(rows), "max_abs_error": max_err,
            "tolerance": 1e-12, "method": "edge-list recount (independent of adjacency)", "details": {}}


def estimate(graph: dict) -> dict:
    return {"work_units": int(graph["node_count"]), "est_seconds": 0.01 * graph["node_count"], "est_peak_rss_bytes": 50_000_000}


DOMAIN = {"network_layer": "assignee_projection", "graph_type": "one_mode_undirected_binary",
          "directed": False, "weighted": False, "requires": []}
SOURCE = {"registry_row_method_id": "TEST_ONLY", "formula_source_ids": [], "native_code_paths": [],
          "native_code_sha256": {}, "notes": "synthetic test fixture"}


# ---- P3 layer fixtures (generic graph dict: one_mode_undirected / one_mode_directed / two_mode) ----

LAYER_OUTPUT_COLUMNS = ["node_id", "graph_type", "degree", "secondary"]


def layer_rows(graph: dict, ego_indices) -> list[dict]:
    """degree + a graph-type-specific secondary count (out-degree for directed, patent count for two-mode)."""
    rows = []
    for i in ego_indices:
        if graph["graph_type"] == "one_mode_directed":
            secondary = len(graph["out_adjacency"][i])
        elif graph["graph_type"] == "two_mode":
            secondary = len(graph["memberships"][i])
        else:
            secondary = len(graph["adjacency"][i])
        rows.append({"node_id": graph["node_ids"][i], "graph_type": graph["graph_type"], "degree": int(graph["degree"][i]),
                     "secondary": int(secondary)})
    return rows


def layer_oracle(graph: dict, rows: list[dict]) -> dict:
    """Independent recount from the pair lists (edge_pairs / arc_pairs) or the membership tuples."""
    ids = graph["node_ids"]
    expected: dict[str, tuple[int, int]] = {}
    if graph["graph_type"] == "one_mode_directed":
        out: dict[str, set] = {n: set() for n in ids}
        inn: dict[str, set] = {n: set() for n in ids}
        for s, d in graph["arc_pairs"]:
            out[s].add(d)
            inn[d].add(s)
        expected = {n: (len(out[n] | inn[n]), len(out[n])) for n in ids}
    elif graph["graph_type"] == "two_mode":
        counts = {n: 0 for n in ids}
        for i, patents in enumerate(graph["memberships"]):
            counts[ids[i]] = len(set(graph["patent_ids"][p] for p in patents))
        expected = {n: (counts[n], counts[n]) for n in ids}
    else:
        deg = {n: 0 for n in ids}
        for u, v in graph["edge_pairs"]:
            deg[u] += 1
            deg[v] += 1
        expected = {n: (deg[n], deg[n]) for n in ids}
    bad = sum(1 for r in rows if (r["degree"], r["secondary"]) != expected[r["node_id"]] or r["graph_type"] != graph["graph_type"])
    return {"status": "PASS" if bad == 0 and len(rows) == len(ids) else "FAIL", "checked_units": len(rows),
            "max_abs_error": float(bad), "tolerance": 0.0, "method": "pair-list recount", "details": {}}


def layer_domain(layers: list[str], graph_type: str) -> dict:
    return {"network_layers": layers, "graph_type": graph_type, "requires": []}
