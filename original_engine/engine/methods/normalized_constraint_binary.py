"""Plugin: normalized_constraint_binary (Everett & Borgatti 2020, Eq. (5)) on the binary assignee projection.

N_i = (C_i - min(k)) / (max(k) - min(k)), min = 1/k, max = Eq. (4) conjectured maximum, for k >= 2.
Native: closure_20261204/native_eb20_binary_constraint_bounds.py::normalize_binary_constraint (and
binary_constraint_bounds), called directly per ego on the raw binary Burt constraint C_i, which is
evaluated sparsely (native binary_constraint is dense n x n).
Boundary: k < 2 -> normalized value 1.0, the registry's separately labelled pre-existing convention (NOT
Eq. (5)); the row carries boundary_convention.  Raw constraint and bounds of an isolate stay undefined.
No clipping: a value > 1 would expose a counter-example to the conjectured maximum.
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

METHOD_ID = "normalized_constraint_binary"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_eb20_binary_constraint_bounds",)
NATIVE_FUNCTION = "native_eb20_binary_constraint_bounds.normalize_binary_constraint"
K_LT_2_CONVENTION = "K_LT_2_NORMALIZED_1_REGISTERED_CONVENTION_NOT_EQ5"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ5_BINARY_NORMALIZATION_WITH_EQ4_CONJECTURED_MAX",
    "k_lt_2_normalized_value": 1.0,
    "clip": False,
    "raw_isolate_semantics": "undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_eb20_binary_constraint_bounds.py::test_normalization_preserves_source_formula_and_declared_boundary_convention",
    "Binary undirected only; k<2 value 1 is the registry's declared boundary convention, maximum for k>=8 is conjectural.",
)
OUTPUT_COLUMNS = ["node_id", "degree", "raw_constraint", "constraint_minimum", "constraint_maximum_conjecture",
                  "normalized_constraint", "boundary_convention", "undefined_reason"]
TOLERANCE = 1e-10


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    native = C.load_native("native_eb20_binary_constraint_bounds")
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        k = degree[i]
        raw = C.ego_raw_constraint(adjacency, degree, i) if k > 0 else None
        lo, hi = native.binary_constraint_bounds(k)
        normalized = native.normalize_binary_constraint(float("nan") if raw is None else raw, k)
        rows.append({
            "node_id": ids[i], "degree": k, "raw_constraint": raw,
            "constraint_minimum": C.to_float_or_none(lo), "constraint_maximum_conjecture": C.to_float_or_none(hi),
            "normalized_constraint": C.to_float_or_none(normalized),
            "boundary_convention": K_LT_2_CONVENTION if k < 2 else None,
            "undefined_reason": "ISOLATE_RAW_CONSTRAINT_AND_BOUNDS_UNDEFINED" if k == 0 else None,
        })
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _bounds_transcribed(k: int) -> tuple[float, float]:
    hi = (2 * k - 1) ** 2 / k ** 3 if k < 8 else ((k + 1) ** 2 * (k * k + 4 * k - 4)) / (4 * k ** 4)
    return 1.0 / k, hi


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    import networkx as nx

    degree = graph["degree"]

    def expect_from_raw(raw: float, k: int) -> dict:
        lo, hi = _bounds_transcribed(k)
        normalized = 1.0 if k < 2 else (raw - lo) / (hi - lo)
        return {"raw_constraint": raw, "constraint_minimum": lo, "constraint_maximum_conjecture": hi,
                "normalized_constraint": normalized}

    def row_check(row, i):
        expected = K_LT_2_CONVENTION if degree[i] < 2 else None
        return row["boundary_convention"] == expected and row["degree"] == degree[i]

    def isolate_ok(row):
        return (row["normalized_constraint"] == 1.0 and row["boundary_convention"] == K_LT_2_CONVENTION
                and row["raw_constraint"] is None and bool(row["undefined_reason"]))

    return L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE, isolate_ok=isolate_ok, row_check=row_check,
        sparse_expect=lambda ref, i: expect_from_raw(ref.ego(i)["total"], degree[i]),
        nx_expect=lambda G, i: expect_from_raw(nx.constraint(G, nodes=[i])[i], degree[i]),
        method="raw from scipy sparse P[i]@P (every selected ego) and nx.constraint (bounded two-hop graph) + Eq.(4)/(5) "
               "transcription + k<2 convention; P0 core_constraint parity skipped (None)")


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)
    import networkx as nx

    degree, ids = graph["degree"], graph["node_ids"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    bad = 0
    for i in isolates:
        row = by_index[i]
        bad += (row["normalized_constraint"] != 1.0 or row["boundary_convention"] != K_LT_2_CONVENTION
                or row["raw_constraint"] is not None or not row["undefined_reason"])
    G = C.nx_two_hop_graph(graph, [i for i in egos if degree[i] <= C.NX_ORACLE_MAX_DEGREE])
    core = graph.get("core_constraint") or {}
    max_raw = max_norm = 0.0
    n_nx = n_core = unverified = 0
    for i in egos:
        row = by_index[i]
        k = degree[i]
        reference = None
        if k <= C.NX_ORACLE_MAX_DEGREE:
            reference = nx.constraint(G, nodes=[i])[i]
            n_nx += 1
        stored = core.get(ids[i])
        if stored is not None:
            max_raw = max(max_raw, C.abs_err(row["raw_constraint"], stored))
            reference = stored if reference is None else reference
            n_core += 1
        if reference is None:
            unverified += 1
            continue
        max_raw = max(max_raw, C.abs_err(row["raw_constraint"], reference))
        if k < 2:
            bad += row["normalized_constraint"] != 1.0 or row["boundary_convention"] != K_LT_2_CONVENTION
            continue
        lo, hi = _bounds_transcribed(k)
        bad += row["boundary_convention"] is not None
        max_norm = max(max_norm, C.abs_err(row["normalized_constraint"], (reference - lo) / (hi - lo)),
                       C.abs_err(row["constraint_minimum"], lo), C.abs_err(row["constraint_maximum_conjecture"], hi))
    max_err = max(max_raw, max_norm)
    ok = max_err <= TOLERANCE and bad == 0 and unverified == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "raw from nx.constraint per node / P0 core_constraint + Eq.(4)/(5) transcription + k<2 convention",
                           {"selection": selection, "networkx_checked": n_nx, "core_constraint_checked": n_core,
                            "raw_max_abs_error": max_raw, "normalized_max_abs_error": max_norm,
                            "isolates_checked": len(isolates), "convention_failures": int(bad),
                            "egos_without_independent_check": unverified})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return L.estimate(graph, compute="burt", rows=len(graph["degree"]))
    return {**C.estimate(graph, oracle="nx_plus_core"), "est_output_bytes": L.output_bytes(len(graph["degree"]))}
