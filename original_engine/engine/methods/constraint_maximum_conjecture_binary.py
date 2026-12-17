"""Plugin: constraint_maximum_conjecture_binary (Everett & Borgatti 2020, Eq. (4) conjectured maximum).

max(k) = (2k-1)^2 / k^3 for k < 8 ; ((k+1)^2 (k^2+4k-4)) / (4 k^4) for k >= 8 (authors' conjecture).
Native: closure_20261204/native_eb20_binary_constraint_bounds.py::binary_constraint_bounds(k)[1], called
directly per ego.  k = 0: undefined (None).  The value is labelled as a conjecture, never as a theorem.
Oracle (independent of the native call): Eq. (4) transcribed from the source on all units, plus NetworkX
constraint of the published extremal ego networks (complete ego network for k<8, shadow ego for k>=8)
for every observed k <= 40.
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

METHOD_ID = "constraint_maximum_conjecture_binary"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_eb20_binary_constraint_bounds",)
NATIVE_FUNCTION = "native_eb20_binary_constraint_bounds.binary_constraint_bounds[1]"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ4_CONJECTURED_BINARY_MAXIMUM",
    "piecewise_switch_degree": 8,
    "isolate_semantics": "undefined_null_k0",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_binary_constraint_bounds.py::test_complete_and_shadow_ego_candidates_match_published_conjecture",
    "Binary undirected only; maximum is the authors' conjecture (exhaustively verified only for k=2..5 in the closure test).",
)
OUTPUT_COLUMNS = ["node_id", "degree", "constraint_maximum_conjecture_binary", "maximum_status", "undefined_reason"]
TOLERANCE = 1e-12
STRUCTURAL_MAX_K = 40


def _status(k: int) -> str | None:
    if k <= 0:
        return None
    return "EQ4_CONJECTURE_COMPLETE_EGO_K_LT_8" if k < 8 else "EQ4_CONJECTURE_SHADOW_EGO_K_GE_8"


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    native = C.load_native("native_eb20_binary_constraint_bounds")
    degree, ids = graph["degree"], graph["node_ids"]
    cache: dict[int, float | None] = {}
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        k = degree[i]
        if k not in cache:
            cache[k] = C.to_float_or_none(native.binary_constraint_bounds(k)[1])
        rows.append({"node_id": ids[i], "degree": k, "constraint_maximum_conjecture_binary": cache[k],
                     "maximum_status": _status(k), "undefined_reason": None if k > 0 else "ISOLATE_K0_BOUND_UNDEFINED"})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _eq4_transcribed(k: int) -> float:
    if k < 8:
        return (2 * k - 1) ** 2 / k ** 3
    return ((k + 1) ** 2 * (k * k + 4 * k - 4)) / (4 * k ** 4)


def _structural_maximum(k: int) -> float:
    import networkx as nx

    G = nx.star_graph(k)
    if k < 8:
        G.add_edges_from((a, b) for a in range(1, k + 1) for b in range(a + 1, k + 1))
    else:
        G.add_edges_from((1, b) for b in range(2, k + 1))  # alter 1 is the shadow ego
    return nx.constraint(G, nodes=[0])[0]


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    max_formula = 0.0
    bad = 0
    for i, row in by_index.items():
        k = degree[i]
        bad += row["degree"] != k or row["maximum_status"] != _status(k)
        if k == 0:
            bad += row["constraint_maximum_conjecture_binary"] is not None or not row["undefined_reason"]
            continue
        max_formula = max(max_formula, C.abs_err(row["constraint_maximum_conjecture_binary"], _eq4_transcribed(k)))
    observed_k = sorted({degree[i] for i in by_index if 0 < degree[i] <= STRUCTURAL_MAX_K})
    max_struct = max((abs(_structural_maximum(k) - _eq4_transcribed(k)) for k in observed_k), default=0.0)
    max_err = max(max_formula, max_struct)
    ok = max_err <= TOLERANCE and bad == 0
    return C.oracle_result(ok, len(by_index), max_err, TOLERANCE,
                           "Eq.(4) transcription on all units + nx.constraint of extremal ego networks for observed k<=40",
                           {"formula_checked": len(by_index), "formula_max_abs_error": max_formula,
                            "structural_degrees_checked": len(observed_k), "structural_max_abs_error": max_struct,
                            "status_isolate_or_degree_failures": int(bad)})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="scalar", rows=len(graph["degree"]), oracle="scalar")
    return {**C.estimate(graph, oracle="scalar"), "est_output_bytes": L.output_bytes(len(graph["degree"]))}
