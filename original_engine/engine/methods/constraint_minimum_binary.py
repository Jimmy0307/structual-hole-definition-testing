"""Plugin: constraint_minimum_binary (Everett & Borgatti 2020 binary minimum, 1/k).

Native: closure_20261204/native_eb20_binary_constraint_bounds.py::binary_constraint_bounds(k)[0], called
directly per ego (scalar, cheap).  k = 0: undefined (native NaN -> None).
Oracle (independent of the native call): the source formula 1/k transcribed from the registry, plus the
structural check that NetworkX constraint of a k-star centre equals the bound for every observed k <= 40.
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

METHOD_ID = "constraint_minimum_binary"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_eb20_binary_constraint_bounds",)
NATIVE_FUNCTION = "native_eb20_binary_constraint_bounds.binary_constraint_bounds[0]"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_BINARY_MINIMUM_1_OVER_K",
    "isolate_semantics": "undefined_null_k0",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_binary_constraint_bounds.py::test_minimum_is_inverse_degree_for_alter_independent_ego_graphs",
    "Binary undirected only; bound depends on ego degree k only.",
)
OUTPUT_COLUMNS = ["node_id", "degree", "constraint_minimum_binary", "undefined_reason"]
TOLERANCE = 1e-12
STRUCTURAL_MAX_K = 40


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
            cache[k] = C.to_float_or_none(native.binary_constraint_bounds(k)[0])
        rows.append({"node_id": ids[i], "degree": k, "constraint_minimum_binary": cache[k],
                     "undefined_reason": None if k > 0 else "ISOLATE_K0_BOUND_UNDEFINED"})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _structural_minimum(k: int) -> float:
    import networkx as nx

    return nx.constraint(nx.star_graph(k), nodes=[0])[0]


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    max_formula = 0.0
    isolate_bad = 0
    for i, row in by_index.items():  # every unit: scalar check is O(1)
        k = degree[i]
        if row["degree"] != k:
            isolate_bad += 1
        if k == 0:
            isolate_bad += row["constraint_minimum_binary"] is not None or not row["undefined_reason"]
            continue
        max_formula = max(max_formula, C.abs_err(row["constraint_minimum_binary"], 1.0 / k))
    observed_k = sorted({degree[i] for i in by_index if 0 < degree[i] <= STRUCTURAL_MAX_K})
    max_struct = max((abs(_structural_minimum(k) - 1.0 / k) for k in observed_k), default=0.0)
    max_err = max(max_formula, max_struct)
    ok = max_err <= TOLERANCE and isolate_bad == 0
    return C.oracle_result(ok, len(by_index), max_err, TOLERANCE,
                           "source formula 1/k on all units + nx.constraint(star_graph(k)) for observed k<=40",
                           {"formula_checked": len(by_index), "formula_max_abs_error": max_formula,
                            "structural_degrees_checked": len(observed_k), "structural_max_abs_error": max_struct,
                            "isolate_or_degree_failures": int(isolate_bad)})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="scalar", rows=len(graph["degree"]), oracle="scalar")
    return {**C.estimate(graph, oracle="scalar"), "est_output_bytes": L.output_bytes(len(graph["degree"]))}
