"""Plugin: bridges (F06, Tarjan 1972 lowpoint) on assignee_projection.

Per-edge LIST of bridges (registered output: undirected edges whose deletion increases the component count), from
closure_20261207_final/tarjan_articulation_bridges.py::articulation_bridges (imported after sha256 check).
Each bridge is oriented by node index (node_u has the lower index); rows sorted by (index_u, index_v).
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
        return L.estimate(graph, compute="tarjan", rows=max(0, graph["node_count"] - 1), row_kind="edge_list", oracle="none",
                          extra_rss_per_edge=470.0)
    return {"work_units": n + m, "est_seconds": 1.0 + 4.0e-6 * (n + 2 * m),
            "est_peak_rss_bytes": int(250_000_000 + 900 * n + 700 * m),
            "est_output_bytes": L.output_bytes(max(0, graph["node_count"] - 1), "edge_list")}


def _nx_graph(graph: dict):
    import networkx as nx

    g = nx.Graph()
    g.add_nodes_from(graph["node_ids"])
    g.add_edges_from(L.edge_pairs_by_id(graph))
    return g

METHOD_ID = "bridges"
UNIT_LEVEL = "edge_list"

SOURCE = {
    "registry_row_method_id": "bridges",
    "formula_source_ids": "Tarjan1972_lowpoint_biconnectivity",
    "formula_locators": "Tarjan (1972) SIAM J. Comput. doi:10.1137/0201010 pp. 150-154",
    "native_code_paths": [C.TARJAN_REL],
    "native_code_sha256": {C.TARJAN_REL: C.TARJAN_SHA256},
    "native_function": "tarjan_articulation_bridges.articulation_bridges -> [1] bridges",
    "native_test_sha256": C.TARJAN_TEST_SHA256,
    "closure_receipt_id": "NATIVE-F06-bridges-20261207",
    "notes": "Output contract: list of bridge edges; non-bridge edges are not listed.",
}

OUTPUT_COLUMNS = ["unit_id", "node_u", "node_v"]


def _bridge_index_pairs(graph: dict) -> list[tuple[int, int]]:
    _, bridges = _global(graph)
    pos = {node: i for i, node in enumerate(graph["node_ids"])}
    out = []
    for a, b in bridges:
        i, j = pos[a], pos[b]
        out.append((i, j) if i < j else (j, i))
    return sorted(out)


def _row(graph: dict, i: int, j: int) -> dict:
    u, v = graph["node_ids"][i], graph["node_ids"][j]
    return {"unit_id": f"{u}|{v}", "node_u": u, "node_v": v}


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    """Bridges whose lower-index endpoint is in ego_indices, in ego order (chunks partition the bridge list)."""
    by_low: dict[int, list[int]] = {}
    for i, j in _bridge_index_pairs(graph):
        by_low.setdefault(i, []).append(j)
    return [_row(graph, i, j) for i in ego_indices for j in by_low.get(i, ())]


def graph_level(graph: dict, parameters: dict) -> list[dict] | None:
    return [_row(graph, i, j) for i, j in _bridge_index_pairs(graph)]


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import networkx as nx

    expected = {frozenset(e) for e in nx.bridges(_nx_graph(graph))}
    observed = [frozenset((r["node_u"], r["node_v"])) for r in rows]
    obs_set = set(observed)
    sym = expected.symmetric_difference(obs_set)
    dup = len(observed) - len(obs_set)
    status = "PASS" if not sym and dup == 0 else "FAIL"
    return {
        "status": status,
        "checked_units": int(graph["edge_count"]),
        "max_abs_error": float(len(sym) + dup),
        "tolerance": 0.0,
        "method": "networkx.bridges (chain-decomposition, independent implementation); every edge classified",
        "details": {"expected_bridges": len(expected), "observed_bridges": len(obs_set), "symmetric_difference": len(sym),
                    "duplicates": dup},
    }
