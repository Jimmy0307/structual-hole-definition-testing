"""Plugin: articulation (F06, Tarjan 1972 lowpoint) on assignee_projection.

Per-node indicator over ALL nodes (isolates included, always False), from the registered native function
closure_20261207_final/tarjan_articulation_bridges.py::articulation_bridges (imported after sha256 check).
P3 (2026-12-08): layer-aware.  DOMAIN["network_layers"] lists every one-mode undirected layer on which the registry
and the queue apply this method; sidecar layers are read through their hash-verified NETWORK_RECEIPT.json.  The
assignee_projection code path (compute, oracle, estimate) is unchanged; sidecar oracles skip the P0 core_constraint
parity (core_constraint is None there) and use independent sparse / native / NetworkX references instead.
Sidecar layers: edge pairs are mapped to node ids before the native call; estimate_work includes the NetworkX
oracle graph (dense CPC layers can exceed the harness RSS cap and are then reported, not silently run).
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import _bridge_cooc_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

PLUGIN_VERSION = "1.1.0"

DOMAIN = {
    "network_layer": "assignee_projection",
    "graph_type": L.GT_UNDIRECTED,
    "network_layers": [L.ASSIGNEE, *L.PROJECTION_LAYERS],
    "directed": False,
    "weighted": False,
    "requires": [],
}

PARAMETERS = {
    "algorithm": "Tarjan (1972) iterative DFS lowpoint, undirected simple graph",
    "edge_weights": "ignored/not accepted (binary topology only)",
    "disconnected_graphs": "processed componentwise",
    "isolates": "never articulation vertices; incident to no bridge",
    "randomness": "none",
}

_CACHE: dict = {}


def _global(graph: dict) -> tuple[frozenset, frozenset]:
    """Run the native algorithm once per graph object (single-entry cache holds a reference, so ids stay valid)."""
    key = (id(graph["node_ids"]), id(graph["edge_pairs"]))
    hit = _CACHE.get("entry")
    if hit is not None and hit[0] == key and hit[1] is graph["edge_pairs"]:
        return hit[2]
    result = C.tarjan_native()(graph["node_ids"], L.edge_pairs_by_id(graph))
    _CACHE["entry"] = (key, graph["edge_pairs"], result)
    return result


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or (
        C.base_domain_failures(graph) + C.native_hash_failures(C.TARJAN_PATH, C.TARJAN_SHA256))


def estimate_work(graph: dict) -> dict:
    n, m = int(graph["node_count"]), int(graph["edge_count"])
    if L.is_sidecar(graph):  # rows: upper bound; id edge pairs (~120 B/edge) + nx oracle graph (~350 B/edge)
        return L.estimate(graph, compute="tarjan", rows=graph["node_count"], row_kind="node", oracle="none",
                          extra_rss_per_edge=470.0)
    return {"work_units": n + m, "est_seconds": 1.0 + 4.0e-6 * (n + 2 * m),
            "est_peak_rss_bytes": int(250_000_000 + 900 * n + 700 * m),
            "est_output_bytes": L.output_bytes(graph["node_count"], "node")}


def _nx_graph(graph: dict):
    import networkx as nx

    g = nx.Graph()
    g.add_nodes_from(graph["node_ids"])
    g.add_edges_from(L.edge_pairs_by_id(graph))
    return g

METHOD_ID = "articulation"
UNIT_LEVEL = "node"

SOURCE = {
    "registry_row_method_id": "articulation",
    "formula_source_ids": "Tarjan1972_lowpoint_biconnectivity",
    "formula_locators": "Tarjan (1972) SIAM J. Comput. doi:10.1137/0201010 pp. 150-154",
    "native_code_paths": [C.TARJAN_REL],
    "native_code_sha256": {C.TARJAN_REL: C.TARJAN_SHA256},
    "native_function": "tarjan_articulation_bridges.articulation_bridges -> [0] articulation vertices",
    "native_test_sha256": C.TARJAN_TEST_SHA256,
    "closure_receipt_id": "NATIVE-F06-articulation-20261207",
    "notes": "Output contract: articulation vertices of an undirected simple graph; rendered as a per-node indicator.",
}

OUTPUT_COLUMNS = ["node_id", "degree", "is_articulation"]


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    articulation, _ = _global(graph)
    ids, deg = graph["node_ids"], graph["degree"]
    return [{"node_id": ids[i], "degree": int(deg[i]), "is_articulation": ids[i] in articulation} for i in ego_indices]


def graph_level(graph: dict, parameters: dict) -> list[dict] | None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import networkx as nx

    expected = set(nx.articulation_points(_nx_graph(graph)))
    ids = graph["node_ids"]
    ids_set = set(ids)
    seen = [r["node_id"] for r in rows]
    mismatches = [r["node_id"] for r in rows if bool(r["is_articulation"]) != (r["node_id"] in expected)]
    coverage_ok = len(set(seen)) == len(seen) and set(seen) <= ids_set
    full = set(seen) == ids_set
    missed = (expected - set(seen)) if full else set()
    status = "PASS" if (coverage_ok and not mismatches and not missed) else "FAIL"
    return {
        "status": status,
        "checked_units": len(rows),
        "max_abs_error": 1.0 if mismatches or missed else 0.0,
        "tolerance": 0.0,
        "method": "networkx.articulation_points (biconnected-component DFS, independent implementation) on all rows",
        "details": {"mismatches": len(mismatches), "first_mismatches": mismatches[:10], "rows_cover_all_nodes": full,
                    "expected_articulation_count": len(expected), "coverage_ok": coverage_ok},
    }
