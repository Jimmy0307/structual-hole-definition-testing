"""Plugin: dyadic_component (Everett & Borgatti 2020, Eq. (1)) on the binary assignee projection.

c_ij = (p_ij + sum_q p_iq p_qj)^2 for every ego-alter pair (j in N(i)).
Native: native_eb20_constraint_decomposition.py::constraint_decomposition()["dyadic_constraint_components"].
Unit = ordered (ego, alter) pair.  An isolate ego has no dyads; it is emitted as one placeholder row with
alter_id None and c_ij None (undefined), so ego coverage stays explicit.  Non-edge cells are not emitted
(they are structural zeros in the native matrix, not measured dyads).
P3 (2026-12-08): layer-aware.  DOMAIN["network_layers"] lists every one-mode undirected layer on which the registry
and the queue apply this method; sidecar layers are read through their hash-verified NETWORK_RECEIPT.json.  The
assignee_projection code path (compute, oracle, estimate) is unchanged; sidecar oracles skip the P0 core_constraint
parity (core_constraint is None there) and use independent sparse / native / NetworkX references instead.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

METHOD_ID = "dyadic_component"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "pair"  # ordered (ego, alter) dyads, partitioned by ego index; isolates get one placeholder row
NATIVE_MODULES = ("native_eb20_constraint_decomposition",)
NATIVE_FUNCTION = "native_eb20_constraint_decomposition.constraint_decomposition[dyadic_constraint_components]"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ1_DYADIC_UNDIRECTED_BINARY_UNIT_WEIGHT_SPECIALIZATION",
    "tie_weight": 1.0,
    "unit": "ordered_ego_alter_pair_over_existing_edges",
    "isolate_semantics": "single_placeholder_row_undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_constraint_decomposition.py::test_dyadic_component_matches_scalar_oracle[A0,A1]",
    "Binary specialization; sum over an ego's dyads equals its raw Burt constraint.",
)
OUTPUT_COLUMNS = ["unit_id", "ego_id", "alter_id", "ego_degree", "p_ij", "indirect_share", "c_ij", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        ego = ids[i]
        if degree[i] == 0:
            rows.append({"unit_id": f"{ego}|", "ego_id": ego, "alter_id": None, "ego_degree": 0, "p_ij": None,
                         "indirect_share": None, "c_ij": None, "undefined_reason": "ISOLATE_UNDEFINED_NO_ALTERS"})
            continue
        for j, direct, indirect in C.ego_dyads(adjacency, degree, i):
            rows.append({"unit_id": f"{ego}|{ids[j]}", "ego_id": ego, "alter_id": ids[j], "ego_degree": degree[i],
                         "p_ij": direct, "indirect_share": indirect, "c_ij": (direct + indirect) ** 2,
                         "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> list[dict]:
    """UNIT_LEVEL "pair": the harness runs pair-level plugins in graph mode, so return every ego's dyads at once.

    Same rows, same order as concatenating compute_chunk over ego indices 0..n-1 (no new formula).
    """
    return compute_chunk(graph, list(range(len(graph["node_ids"]))), parameters)


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    native = C.load_native("native_eb20_constraint_decomposition")
    adjacency = graph["adjacency"]
    run = L.native_local_eval(graph, native.constraint_decomposition)

    def native_dyadic(i):
        dyadic = run(i)["dyadic_constraint_components"]
        return {j: dyadic[0, t] for t, j in enumerate(adjacency[i], start=1)}

    return L.dyad_oracle(graph, rows, "c_ij", sample_seed=sample_seed, tol=TOLERANCE, native_dyadic=native_dyadic,
                         method="scipy sparse (P[i]@P) c_ij on every selected ego + native dyadic_constraint_components "
                                "on exact local reduction (seeded subset) + nx.local_constraint (bounded two-hop graph)")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)
    import networkx as nx

    native = C.load_native("native_eb20_constraint_decomposition")
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    position = {node: i for i, node in enumerate(ids)}
    by_ego: dict[int, dict] = {}
    structure_bad = 0
    for row in rows:
        if row["ego_id"] not in position:
            raise ValueError(f"ORACLE_ROW_UNKNOWN_NODE:{row['ego_id']}")
        i = position[row["ego_id"]]
        alters = by_ego.setdefault(i, {})
        key = row["alter_id"]
        if key in alters:
            structure_bad += 1
        alters[key] = row
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_ego), sample_seed)
    isolate_bad = sum(
        1 for i in isolates
        if list(by_ego[i]) != [None] or by_ego[i][None]["c_ij"] is not None or not by_ego[i][None]["undefined_reason"]
    )
    nx_egos = [i for i in egos if degree[i] <= C.NX_ORACLE_MAX_DEGREE]
    G = C.nx_two_hop_graph(graph, nx_egos)
    max_native = max_nx = 0.0
    n_native = n_nx = units = unverified = 0
    for i in egos:
        observed = by_ego[i]
        if set(observed) != {ids[j] for j in adjacency[i]}:
            structure_bad += 1
            continue
        units += len(observed)
        covered = False
        if degree[i] <= C.NATIVE_ORACLE_MAX_DEGREE:
            A, local = C.native_local_valued_matrix(adjacency, degree, i)
            dyadic = native.constraint_decomposition(A)["dyadic_constraint_components"]
            for t, j in enumerate(local[1:], start=1):
                max_native = max(max_native, C.abs_err(observed[ids[j]]["c_ij"], dyadic[0, t]))
            n_native += 1
            covered = True
        if degree[i] <= C.NX_ORACLE_MAX_DEGREE:
            for j in adjacency[i]:
                max_nx = max(max_nx, C.abs_err(observed[ids[j]]["c_ij"], nx.local_constraint(G, i, j)))
            n_nx += 1
            covered = True
        unverified += not covered
    max_err = max(max_native, max_nx)
    ok = max_err <= TOLERANCE and isolate_bad == 0 and structure_bad == 0 and unverified == 0
    return C.oracle_result(ok, units + len(isolates), max_err, TOLERANCE,
                           "native dyadic_constraint_components on exact local reduction + nx.local_constraint per dyad",
                           {"selection": selection, "egos_checked": len(egos), "native_egos_checked": n_native,
                            "native_max_abs_error": max_native, "networkx_egos_checked": n_nx,
                            "networkx_max_abs_error": max_nx, "isolates_checked": len(isolates),
                            "isolate_convention_failures": isolate_bad, "dyad_support_failures": structure_bad,
                            "egos_without_independent_check": unverified})


def estimate_work(graph: dict) -> dict:
    n = max(1, len(graph["node_ids"]))
    rows_per_node = (2 * graph["edge_count"] + graph.get("isolate_count", 0)) / n
    rows = 2 * graph["edge_count"] + graph.get("isolate_count", 0)
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="burt", rows=rows, row_kind="dyad")
    return {**C.estimate(graph, rows_per_node=rows_per_node, bytes_per_row=600, oracle="native_local"),
            "est_output_bytes": L.output_bytes(rows, "dyad")}
