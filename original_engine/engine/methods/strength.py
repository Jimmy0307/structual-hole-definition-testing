"""Plugin: strength (descriptive CONTROL variable; researcher decision R2-Q1(4), 2026-12-09).

Definition (01_FINAL_MEASUREMENT_CONTRACT s2, frozen): "In valued projections, w_ij is the declared nonnegative weight,
strength is s_i = sum_j w_ij".  w_ij = the layer's ALREADY-FROZEN native edge weight only:
  * CPC_subclass_projection / CPC_group_projection: NETWORK_RECEIPT semantic_contract.weights = ["shared_patent_count"]
    (EDGES.parquet; NODES.strength_count is the frozen per-node sum, NETWORK_ARTIFACT_CONTRACT_V1 s2);
  * assignee_projection: PROJECTION_EDGES.parquet shared_patent_count (the frozen count projection of 01 s2 / V2
    network_layers.assignee; NODE_LEVEL_CORE.strength is the frozen per-node sum).
Incidence layers (receipt weights = []) have NO legal weight: no strength domain, no cells (R2-Q1(4)); a binary weight
is never passed off as weighted strength and shared_patent_count is never derived for a layer that does not freeze it.
The assignee fractional 1/(s-1) weight is a distinct frozen sensitivity variant and would need its own method id.
Isolates: s = 0 (empty sum; real zero).  Output is the integer sum.
Analysis role: CONTROL VARIABLE (R2-Q1(8)).  Native: weighted_projection.score_weighted(g, node)['strength'] =
sum(g[node].values()) (sha256 ef8f2519...); compute = exact port over the receipt-verified weights.
Oracle: every node against the frozen per-node column (NODES.strength_count / NODE_LEVEL_CORE.strength) and an
independent numpy bincount re-read of the edge file; NetworkX weighted degree and the native on seeded subsets.
"""
from __future__ import annotations

import math
import random
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_descbetw_common as D  # noqa: E402

METHOD_ID = "strength"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("weighted_projection",)
INPUT_KIND = "tie_counts"
INPUT_WHAT = "tie_counts:shared_patent_count(frozen layer edge weight)"
LAYERS = (D.ASSIGNEE, *D.CPC_ONE_MODE)
DOMAIN = D.one_mode_domain(LAYERS, requires=[INPUT_WHAT], tie_weight_source="shared_patent_count (frozen native)")
PARAMETERS = {
    "formula_version": "STRENGTH_SUM_OF_FROZEN_NATIVE_EDGE_WEIGHTS_01_S2",
    "tie_weight": "shared_patent_count_integer_unrescaled_frozen_layer_weight",
    "layers_without_frozen_weight": "not_declared_no_cells",
    "isolate_semantics": "zero_real_empty_sum",
    "analysis_role": D.CONTROL_ROLE,
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="01_FINAL_MEASUREMENT_CONTRACT.md s2 (s_i = sum_j w_ij); NETWORK_ARTIFACT_CONTRACT_V1 s2 "
                   "(strength_count = sum of shared_patent_count); receipts semantic_contract.weights",
    definition="s_i = sum_j w_ij, w = frozen shared_patent_count of the layer; isolates 0",
    applies_to="one_mode_undirected projections with a frozen edge weight (assignee/CPC_subclass/CPC_group); "
               "incidence layers (weights = []) NOT declared",
    native_function="weighted_projection.score_weighted(g, node)['strength']",
    binding="EXACT_PORT:sum of receipt-verified weights (math.fsum of integer counts)",
    notes="Fractional assignee weight not used (separate frozen sensitivity variant; would need a separate id).")
OUTPUT_COLUMNS = ["node_id", "degree", "strength"]
TOLERANCE = 0.0
NATIVE_SUBSET = 200


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    """NEW graph dict with hash-verified count weights (same attach path as the accepted constraint_count)."""
    if L.is_sidecar(graph):
        return C.attach_weights(graph, L.sidecar_weight_payload(graph, window_id, INPUT_KIND))
    try:
        payload = C.load_tie_counts(graph, window_id)
    except KeyError:
        return dict(graph)
    return C.attach_weights(graph, payload)


def domain_check(graph: dict) -> list[str]:
    failures = L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, ())
    return failures or (C.weighted_failures(graph, INPUT_KIND, INPUT_WHAT) + D.native_failures(NATIVES))


def _int_strength(value: float) -> int:
    out = int(value)
    if float(out) != value:
        raise ValueError("NONINTEGER_STRENGTH_FROM_COUNT_WEIGHTS")
    return out


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    weights = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]["weights"]
    ids, degree = graph["node_ids"], graph["degree"]
    return [{"node_id": ids[i], "degree": degree[i], "strength": _int_strength(math.fsum(weights[i]))}
            for i in C.check_ego_indices(graph, ego_indices)]


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def frozen_column_and_recount(graph: dict, payload: dict):
    """(frozen per-node strength column, independent bincount recount from the edge file) as int64 numpy arrays."""
    import numpy as np
    import pyarrow.parquet as pq

    n = len(graph["node_ids"])
    if L.is_sidecar(graph):
        receipt = L.read_receipt(graph)
        nodes, _ = L.read_nodes(graph, receipt)
        edges, _ = L.read_edges(graph, receipt, ("shared_patent_count",))
        u, v, w = edges["u"], edges["v"], edges["shared_patent_count"].astype(np.int64)
        frozen = nodes["strength_count"]
    else:
        files = {f["role"]: f for f in payload["files"]}
        for rec in files.values():
            if L.sha256_file(rec["path"]) != rec["sha256"]:
                raise ValueError(f"ORACLE_INPUT_SHA256_MISMATCH:{rec['role']}")
        pos = {node: i for i, node in enumerate(graph["node_ids"])}
        t = pq.read_table(files["pair_counts"]["path"], columns=["node_u", "node_v", "shared_patent_count"])
        u = np.fromiter((pos[x] for x in t.column("node_u").to_pylist()), dtype=np.int64)
        v = np.fromiter((pos[x] for x in t.column("node_v").to_pylist()), dtype=np.int64)
        w = t.column("shared_patent_count").to_numpy().astype(np.int64)
        core = pq.read_table(files["node_level_core"]["path"], columns=["node_id", "strength"])
        if core.column("node_id").to_pylist() != list(graph["node_ids"]):
            raise ValueError("ORACLE_NODE_LEVEL_CORE_ORDER_MISMATCH")
        frozen = np.rint(core.column("strength").to_numpy().astype(np.float64)).astype(np.int64)
    recount = np.bincount(u, weights=w, minlength=n) + np.bincount(v, weights=w, minlength=n)
    return frozen.astype(np.int64), np.rint(recount).astype(np.int64)


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import networkx as nx
    import numpy as np

    payload = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]
    adjacency, degree = graph["adjacency"], graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    n = len(degree)
    coverage_ok = len(by_index) == n and all(by_index[i]["degree"] == degree[i] for i in by_index)
    observed = np.asarray([by_index[i]["strength"] for i in range(n)], dtype=np.int64) if coverage_ok else None
    frozen, recount = frozen_column_and_recount(graph, payload)
    frozen_bad = int(np.count_nonzero(observed != frozen)) if coverage_ok else n
    recount_bad = int(np.count_nonzero(observed != recount)) if coverage_ok else n
    iso_bad = sum(1 for i in range(n) if degree[i] == 0 and by_index.get(i, {}).get("strength") != 0)
    egos, _, selection = C.select_oracle_egos(graph, list(range(n)), sample_seed)
    nx_set = D.nx_selection(adjacency, degree, egos, sample_seed)
    weights = payload["weights"]
    nx_bad = 0
    for i in nx_set:
        H = nx.Graph()
        H.add_node(i)
        H.add_weighted_edges_from((i, j, w) for j, w in zip(adjacency[i], weights[i]))
        nx_bad += int(H.degree(i, weight="weight") != by_index[i]["strength"])
    native = D.load_native("weighted_projection")
    pool = [i for i in egos if degree[i] <= 200]
    random.Random(sample_seed + 61).shuffle(pool)
    native_bad = 0
    chosen = pool[:NATIVE_SUBSET] + [i for i in range(n) if degree[i] == 0][:3]
    for i in chosen:
        local = {v: dict(zip(adjacency[v], weights[v])) for v in (i, *adjacency[i])}
        native_bad += int(native.score_weighted(local, i)["strength"] != by_index[i]["strength"])
    ok = coverage_ok and frozen_bad == 0 and recount_bad == 0 and iso_bad == 0 and nx_bad == 0 and native_bad == 0
    return C.oracle_result(ok, n, 0.0 if ok else math.inf, TOLERANCE,
                           "every node vs the frozen per-node strength column and an independent numpy bincount re-read "
                           "of the receipt/hash-verified edge file; NetworkX weighted degree and native "
                           "weighted_projection.score_weighted on seeded subsets", {
                               "layer": L.graph_layer(graph), "selection": selection, "nodes_checked": n,
                               "frozen_column_mismatches": frozen_bad, "recount_mismatches": recount_bad,
                               "isolate_convention_failures": iso_bad, "networkx_checked": len(nx_set),
                               "networkx_mismatches": nx_bad, "native_checked": len(chosen),
                               "native_mismatches": native_bad, "weight_rule": payload["weight_rule"],
                               "analysis_role": D.CONTROL_ROLE})


def estimate_work(graph: dict) -> dict:
    return L.estimate(graph, compute="scalar", rows=len(graph["degree"]), weighted=True, oracle="burt")
