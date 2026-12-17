"""Derived graph-level sidecar for Opsahl_native_closure (R12-B4: "Global Coefficient 作為 Derived Graph-level Sidecar，
不增加 distinct method count").  NOT a plugin: the leading underscore keeps it out of shb_plugin.discover_plugins; it has
no METHOD_ID, no queue row, and it never counts as a method or as an accepted cell.

Definition (source): Opsahl draft R07_opsahl_2013.pdf (sha256 ca9833f8...) PDF p. 8: global two-mode coefficient
  C* = tau*_closed / tau*  over ALL 4-paths whose end nodes and centre are in the primary set; closed = part of >= 1
  6-cycle.  Fig. 3a footnote 3 (PDF p. 7): 5 paths, 3 closed -> 0.6.
Derivation used here: every 4-path a-p-i-q-b has exactly one centre i (the middle primary node) and the local
denominator tau*_i (PDF p. 10) counts exactly the 4-paths centred on i, so tau* = sum_i tau*_i and
tau*_closed = sum_i tau*_i,closed.  The sidecar therefore SUMS the accepted node-level native counts (four_paths,
closed_four_paths); it recomputes nothing natively on production graphs.  metrics_v2.native_closure_reference (the
whole-graph native enumerator, sha256 a427f96c...) is NOT run on production graphs (its loop is sum_i C(deg_i, 2) patent
pairs, e.g. C(91,363, 2) ~ 4e9 for one pooled assignee); it is used only by the small-graph oracle.

Output schema (one row per network_layer x window_id): see SIDECAR_COLUMNS.  R3-Q1(5) fields: source_formula_id,
native_value (None: native global enumerator not executed, reason in native_value_reason), derived_value,
undefined_reason, graph_hash (network_fingerprint_sha256), code_hash, plus node_rows_sha256 of the node-level input.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

SIDECAR_ID = "Opsahl_native_closure__global_derived"
SIDECAR_VERSION = "0.1.0-v34-candidate"
SOURCE_FORMULA_ID = "Opsahl2013_global_4path_6cycle_closure (R07 draft PDF p. 8; derivation via PDF p. 10 local denominators)"
COUNTS_AS_METHOD = False
SIDECAR_COLUMNS = [
    "unit_id", "parent_method_id", "network_layer", "window_id", "graph_hash", "node_rows_sha256",
    "nodes", "focal_nodes_with_paths", "sum_four_paths", "sum_closed_four_paths",
    "derived_value", "undefined_reason", "native_value", "native_value_reason",
    "source_formula_id", "derivation", "code_hash", "counts_as_method",
]


def code_hash() -> str:
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def canonical_rows_sha256(rows: list[dict]) -> str:
    text = "\n".join(json.dumps(r, sort_keys=True, separators=(",", ":")) for r in rows)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def derive(node_rows: list[dict], *, network_layer: str, window_id: str, graph_hash: str) -> dict:
    """Pure: node-level Opsahl rows -> one sidecar row.  Integer sums; global = closed / paths, None if no 4-path."""
    paths = sum(int(r["four_paths"]) for r in node_rows)
    closed = sum(int(r["closed_four_paths"]) for r in node_rows)
    if closed > paths or any(int(r["closed_four_paths"]) > int(r["four_paths"]) for r in node_rows):
        raise ValueError("SIDECAR_INPUT_INVALID:closed_exceeds_paths")
    return {
        "unit_id": f"{network_layer}|{window_id}", "parent_method_id": "Opsahl_native_closure",
        "network_layer": network_layer, "window_id": window_id, "graph_hash": graph_hash,
        "node_rows_sha256": canonical_rows_sha256(node_rows), "nodes": len(node_rows),
        "focal_nodes_with_paths": sum(1 for r in node_rows if int(r["four_paths"]) > 0),
        "sum_four_paths": paths, "sum_closed_four_paths": closed,
        "derived_value": closed / paths if paths else None,
        "undefined_reason": None if paths else "ZERO_FOUR_PATHS_IN_GRAPH",
        "native_value": None,
        "native_value_reason": "NATIVE_GLOBAL_ENUMERATOR_NOT_EXECUTED_ON_PRODUCTION_GRAPH (cost sum_i C(deg_i,2)); "
                               "oracle-checked equal on small graphs",
        "source_formula_id": SOURCE_FORMULA_ID,
        "derivation": "SUM_OF_NODE_LEVEL_NATIVE_COUNTS (each 4-path has exactly one primary centre)",
        "code_hash": code_hash(), "counts_as_method": COUNTS_AS_METHOD,
    }


def oracle_small(Lmap: dict, sidecar_row: dict, native_closure_reference) -> dict:
    """Small graphs: compare with the whole-graph native enumerator metrics_v2.native_closure_reference(incidence)."""
    incidence = [(a, p) for a in sorted(Lmap) for p in sorted(Lmap[a])]
    ref = native_closure_reference(incidence)
    ok = (ref["four_paths"] == sidecar_row["sum_four_paths"] and ref["closed_four_paths"] == sidecar_row["sum_closed_four_paths"]
          and ref["closure"] == sidecar_row["derived_value"])
    return {"status": "PASS" if ok else "FAIL", "reference": ref}


def oracle_graph(graph: dict, node_rows: list[dict], sidecar_row: dict, op_module) -> dict:
    """Production graphs: independent recomputation of tau* (closed form on G = B B^T, every node) and tau*_closed
    (pair-class algebra on EVERY node with tau_i > 0); never calls the native or compute_chunk."""
    from scipy import sparse

    B, G = op_module.shared_matrix(graph)
    Bc = sparse.csc_matrix(B)
    tau, _ = op_module.tau_all(graph, B, G)
    total_paths = int(tau.sum())
    total_closed = 0
    nonzero = [int(i) for i in (tau > 0).nonzero()[0]]
    for i in nonzero:
        p, c = op_module.closed_by_pair_classes(B, Bc, G, i)
        if p != int(tau[i]):
            return {"status": "FAIL", "reason": f"ROUTE_TAU_MISMATCH:{i}"}
        total_closed += c
    expected = total_closed / total_paths if total_paths else None
    ok = (total_paths == sidecar_row["sum_four_paths"] and total_closed == sidecar_row["sum_closed_four_paths"]
          and expected == sidecar_row["derived_value"]
          and sidecar_row["node_rows_sha256"] == canonical_rows_sha256(node_rows))
    return {"status": "PASS" if ok else "FAIL", "nodes_recomputed": len(nonzero), "expected_paths": total_paths,
            "expected_closed": total_closed, "expected_value": expected,
            "method": "closed-form tau* on every node + pair-class algebra closed counts on every node with tau_i > 0"}
