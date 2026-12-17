"""Plugin: triadic_quadratic_components (Everett & Borgatti 2020, Eq. (2) alter-path terms) on the binary
assignee projection.

C_density = 2 sum_j p_ij sum_q p_iq p_qj ; C_hierarchy = sum_j (sum_q p_iq p_qj)^2.
Native: native_eb20_constraint_decomposition.py::constraint_decomposition()["triadic_quadratic_components"].
compute_chunk evaluates the same equation sparsely per ego; the native function is the primary oracle.
Isolates: undefined (None).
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

METHOD_ID = "triadic_quadratic_components"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_eb20_constraint_decomposition",)
NATIVE_FUNCTION = "native_eb20_constraint_decomposition.constraint_decomposition[triadic_quadratic_components]"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ2_TRIADIC_TERMS_UNDIRECTED_BINARY_UNIT_WEIGHT_SPECIALIZATION",
    "tie_weight": 1.0,
    "isolate_semantics": "undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_constraint_decomposition.py::test_triadic_terms_are_the_density_and_hierarchy_terms_only",
    "Binary specialization of the valued undirected formula; only the two alter-path terms of Eq. (2) are reported.",
)
OUTPUT_COLUMNS = ["node_id", "degree", "C_density", "C_hierarchy", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        if degree[i] == 0:
            rows.append({"node_id": ids[i], "degree": 0, "C_density": None, "C_hierarchy": None,
                         "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        _, density, hierarchy, _ = C.ego_three_terms(adjacency, degree, i)
        rows.append({"node_id": ids[i], "degree": degree[i], "C_density": density, "C_hierarchy": hierarchy,
                     "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    import networkx as nx

    native = C.load_native("native_eb20_constraint_decomposition")
    run = L.native_local_eval(graph, native.constraint_decomposition)
    degree = graph["degree"]

    def native_expect(i):
        tri = run(i)["triadic_quadratic_components"]
        return {"C_density": tri["C_density"][0], "C_hierarchy": tri["C_hierarchy"][0]}

    def observed(row):
        both = None if row["C_density"] is None else row["C_density"] + row["C_hierarchy"]
        return {**row, "density_plus_hierarchy": both}

    return L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE, observed=observed,
        isolate_ok=lambda r: r["C_density"] is None and r["C_hierarchy"] is None and bool(r["undefined_reason"]),
        sparse_expect=lambda ref, i: (lambda e: {"C_density": e["C_density"], "C_hierarchy": e["C_hierarchy"]})(ref.ego(i)),
        native_expect=native_expect,
        nx_expect=lambda G, i: {"density_plus_hierarchy": nx.constraint(G, nodes=[i])[i] - 1.0 / degree[i]},
        method="scipy sparse P[i]@P reference on every selected ego + native constraint_decomposition triadic terms on "
               "exact local reduction (seeded subset) + (nx.constraint - 1/k) on bounded two-hop graph")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)
    import networkx as nx

    native = C.load_native("native_eb20_constraint_decomposition")
    adjacency, degree = graph["adjacency"], graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(
        1 for i in isolates
        if by_index[i]["C_density"] is not None or by_index[i]["C_hierarchy"] is not None
        or not by_index[i]["undefined_reason"]
    )
    nx_egos = [i for i in egos if degree[i] <= C.NX_ORACLE_MAX_DEGREE]
    G = C.nx_two_hop_graph(graph, nx_egos)
    max_native = max_nx = 0.0
    n_native = n_nx = unverified = 0
    for i in egos:
        row = by_index[i]
        covered = False
        if degree[i] <= C.NATIVE_ORACLE_MAX_DEGREE:
            A, _ = C.native_local_valued_matrix(adjacency, degree, i)
            tri = native.constraint_decomposition(A)["triadic_quadratic_components"]
            max_native = max(max_native, C.abs_err(row["C_density"], tri["C_density"][0]),
                             C.abs_err(row["C_hierarchy"], tri["C_hierarchy"][0]))
            n_native += 1
            covered = True
        if degree[i] <= C.NX_ORACLE_MAX_DEGREE:
            # independent route: C_density + C_hierarchy = nx constraint - sum_j p_ij^2 = nx constraint - 1/k
            expected = nx.constraint(G, nodes=[i])[i] - 1.0 / degree[i]
            observed = None if row["C_density"] is None else row["C_density"] + row["C_hierarchy"]
            max_nx = max(max_nx, C.abs_err(observed, expected))
            n_nx += 1
            covered = True
        unverified += not covered
    max_err = max(max_native, max_nx)
    ok = max_err <= TOLERANCE and isolate_bad == 0 and unverified == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "native constraint_decomposition on exact local reduction + (nx.constraint - C_size) per node",
                           {"selection": selection, "native_checked": n_native, "native_max_abs_error": max_native,
                            "networkx_checked": n_nx, "networkx_max_abs_error": max_nx,
                            "isolates_checked": len(isolates), "isolate_convention_failures": isolate_bad,
                            "egos_without_independent_check": unverified})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="burt", rows=len(graph["degree"]))
    return {**C.estimate(graph, oracle="native_local"), "est_output_bytes": L.output_bytes(len(graph["degree"]))}
