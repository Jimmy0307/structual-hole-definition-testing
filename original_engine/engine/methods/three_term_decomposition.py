"""Plugin: three_term_decomposition (Everett & Borgatti 2020, Eq. (2)) on the binary assignee projection.

C_size = sum_j p_ij^2 ; C_density = 2 sum_j p_ij sum_q p_iq p_qj ; C_hierarchy = sum_j (sum_q p_iq p_qj)^2.
Native: closure_20261204/native_eb20_constraint_decomposition.py::constraint_decomposition (registry binary
fixture A0).  compute_chunk evaluates the same equation sparsely per ego because the native function is
dense O(n^2) memory; the native function is the primary oracle.  Isolates: undefined (None).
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

METHOD_ID = "three_term_decomposition"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_eb20_constraint_decomposition",)
NATIVE_FUNCTION = "native_eb20_constraint_decomposition.constraint_decomposition"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ1_EQ2_UNDIRECTED_BINARY_UNIT_WEIGHT_SPECIALIZATION",
    "tie_weight": 1.0,
    "isolate_semantics": "undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_constraint_decomposition.py::test_three_term_decomposition_matches_scalar_oracle[A0,A1]",
    "Binary specialization of the valued undirected formula (registry fixture A0 is binary). Sum of terms is the raw Burt constraint.",
)
OUTPUT_COLUMNS = ["node_id", "degree", "C_size", "C_density", "C_hierarchy", "overall_constraint", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        if degree[i] == 0:
            rows.append({"node_id": ids[i], "degree": 0, "C_size": None, "C_density": None,
                         "C_hierarchy": None, "overall_constraint": None, "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        size, density, hierarchy, total = C.ego_three_terms(adjacency, degree, i)
        rows.append({"node_id": ids[i], "degree": degree[i], "C_size": size, "C_density": density,
                     "C_hierarchy": hierarchy, "overall_constraint": total, "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    import networkx as nx

    native = C.load_native("native_eb20_constraint_decomposition")
    terms = ("C_size", "C_density", "C_hierarchy")
    run = L.native_local_eval(graph, native.constraint_decomposition)

    def native_expect(i):
        res = run(i)
        return {**{t: res["three_terms"][t][0] for t in terms}, "overall_constraint": res["overall_constraint"][0]}

    def sparse_expect(ref, i):
        e = ref.ego(i)
        return {"C_size": e["C_size"], "C_density": e["C_density"], "C_hierarchy": e["C_hierarchy"],
                "overall_constraint": e["total"]}

    return L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE,
        isolate_ok=lambda r: all(r[c] is None for c in (*terms, "overall_constraint")) and bool(r["undefined_reason"]),
        sparse_expect=sparse_expect, native_expect=native_expect,
        nx_expect=lambda G, i: {"overall_constraint": nx.constraint(G, nodes=[i])[i]},
        method="scipy sparse P[i]@P reference on every selected ego + native constraint_decomposition on exact local "
               "reduction (seeded cost-capped subset) + nx.constraint on bounded two-hop graph; core parity skipped")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)
    import networkx as nx

    native = C.load_native("native_eb20_constraint_decomposition")
    adjacency, degree = graph["adjacency"], graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    terms = ("C_size", "C_density", "C_hierarchy")
    max_native = max_nx = max_core = 0.0
    n_native = n_nx = n_core = 0
    isolate_bad = 0
    for i in isolates:
        row = by_index[i]
        if any(row[c] is not None for c in (*terms, "overall_constraint")) or not row["undefined_reason"]:
            isolate_bad += 1
    nx_egos = [i for i in egos if degree[i] <= C.NX_ORACLE_MAX_DEGREE]
    G = C.nx_two_hop_graph(graph, nx_egos)
    core = graph.get("core_constraint") or {}
    unverified = 0
    for i in egos:
        row = by_index[i]
        covered = False
        if degree[i] <= C.NATIVE_ORACLE_MAX_DEGREE:
            covered = True
            A, _ = C.native_local_valued_matrix(adjacency, degree, i)
            res = native.constraint_decomposition(A)
            expected = {t: res["three_terms"][t][0] for t in terms}
            expected["overall_constraint"] = res["overall_constraint"][0]
            for key, value in expected.items():
                max_native = max(max_native, C.abs_err(row[key], value))
            n_native += 1
        if degree[i] <= C.NX_ORACLE_MAX_DEGREE:
            max_nx = max(max_nx, C.abs_err(row["overall_constraint"], nx.constraint(G, nodes=[i])[i]))
            n_nx += 1
            covered = True
        stored = core.get(graph["node_ids"][i])
        if stored is not None:
            max_core = max(max_core, C.abs_err(row["overall_constraint"], stored))
            n_core += 1
            covered = True
        unverified += not covered
    max_err = max(max_native, max_nx, max_core)
    ok = max_err <= TOLERANCE and isolate_bad == 0 and unverified == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "native constraint_decomposition on exact local reduction + nx.constraint per node + P0 core_constraint parity",
                           {"selection": selection, "native_checked": n_native, "native_max_abs_error": max_native,
                            "networkx_checked": n_nx, "networkx_max_abs_error": max_nx,
                            "core_constraint_checked": n_core, "core_constraint_max_abs_error": max_core,
                            "isolates_checked": len(isolates), "isolate_convention_failures": isolate_bad,
                            "egos_without_independent_check": unverified})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="burt", rows=len(graph["degree"]))
    return {**C.estimate(graph, oracle="native_local"), "est_output_bytes": L.output_bytes(len(graph["degree"]))}
