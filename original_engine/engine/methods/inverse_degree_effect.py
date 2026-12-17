"""Plugin: inverse_degree_effect (Everett & Borgatti 2020; C_size = 1/k for unweighted binary ties).

Native: native_eb20_constraint_decomposition.py::inverse_degree_effect (binary-only).  The registered
binary O=1 special case of C_size.  compute_chunk evaluates 1/k from the P0 degree vector (the native
function needs a dense n x n matrix); the native function on each ego's binary ego network is the oracle.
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

METHOD_ID = "inverse_degree_effect"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_eb20_constraint_decomposition",)
NATIVE_FUNCTION = "native_eb20_constraint_decomposition.inverse_degree_effect"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_C_SIZE_BINARY_INVERSE_DEGREE",
    "tie_weight": 1.0,
    "isolate_semantics": "undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_constraint_decomposition.py::test_inverse_degree_is_binary_special_case_of_tie_concentration",
    "Registered binary O=1 special case; defined only for unweighted binary ties (native rejects non-binary input).",
)
OUTPUT_COLUMNS = ["node_id", "degree", "inverse_degree_effect", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    degree, ids = graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        k = degree[i]
        rows.append({"node_id": ids[i], "degree": k, "inverse_degree_effect": (1.0 / k) if k > 0 else None,
                     "undefined_reason": None if k > 0 else "ISOLATE_UNDEFINED"})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    native = C.load_native("native_eb20_constraint_decomposition")
    adjacency = graph["adjacency"]
    return L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE, native_cost=L.egonet_cost,
        isolate_ok=lambda r: r["inverse_degree_effect"] is None and bool(r["undefined_reason"]),
        sparse_expect=lambda ref, i: {"inverse_degree_effect": 1.0 / ref.degree(i)},
        native_expect=lambda i: {"inverse_degree_effect": native.inverse_degree_effect(
            C.native_ego_binary_matrix(adjacency, i)[0])[0]},
        method="1/k from scipy CSR row counts (every selected ego) + native inverse_degree_effect on binary ego network "
               "(seeded cost-capped subset)")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)
    native = C.load_native("native_eb20_constraint_decomposition")
    adjacency = graph["adjacency"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(1 for i in isolates
                      if by_index[i]["inverse_degree_effect"] is not None or not by_index[i]["undefined_reason"])
    max_native = max_count = 0.0
    for i in egos:
        A, _ = C.native_ego_binary_matrix(adjacency, i)
        max_native = max(max_native, C.abs_err(by_index[i]["inverse_degree_effect"], native.inverse_degree_effect(A)[0]))
        # second route: degree recounted from the stored edge list adjacency, not from graph["degree"]
        max_count = max(max_count, C.abs_err(by_index[i]["inverse_degree_effect"], 1.0 / len(set(adjacency[i]))))
    max_err = max(max_native, max_count)
    ok = max_err <= TOLERANCE and isolate_bad == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "native inverse_degree_effect on binary ego network + adjacency recount",
                           {"selection": selection, "native_checked": len(egos), "native_max_abs_error": max_native,
                            "recount_max_abs_error": max_count, "isolates_checked": len(isolates),
                            "isolate_convention_failures": isolate_bad})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="scalar", rows=len(graph["degree"]), oracle="egonet")
    return {**C.estimate(graph, oracle="egonet"), "est_output_bytes": L.output_bytes(len(graph["degree"]))}
