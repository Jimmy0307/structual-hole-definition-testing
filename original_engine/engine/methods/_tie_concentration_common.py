"""Shared code for the tie_concentration_effect VARIANT plugins (P3, 2026-12-08).  NOT a plugin (no METHOD_ID).

Formula (registry row tie_concentration_effect, native_output_contract "Herfindahl sum_j p_ij^2 for weighted ties";
Everett & Borgatti 2020, Social Networks 62:50-57, Sec. 2, Eq. (2) first term "C-size ... a Herfindal index",
p. 51; p_ij = (a_ij + a_ji) / sum_j (a_ij + a_ji), p. 51):

    H_i = sum_{j in N(i)} p_ij^2 ,   p_ij = w_ij / s_i ,   s_i = sum_x w_ix   (undirected, so a_ij = a_ji = w_ij)

The registry and the source fix the formula but NOT the tie-weight semantics w_ij for the assignee layer;
the variants differ only in w_ij (count vs 1/(s-1) fractional).  Isolates: undefined (native returns NaN).
Native: closure_20261204/native_eb20_constraint_decomposition.py::tie_concentration_effect (sha256 edf9cb6b...),
imported read-only after hash verification and used by the oracle on the exact ego-star reduction (H_i depends
only on ego i's own row of P, so the star {i} U N(i) with ego-alter weights is an exact reduction).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402

NATIVE_MODULES = ("native_eb20_constraint_decomposition",)
NATIVE_FUNCTION = "native_eb20_constraint_decomposition.tie_concentration_effect"
OUTPUT_COLUMNS = ["node_id", "degree", "strength", "tie_concentration", "undefined_reason"]
TOLERANCE = 1e-12
TEST_EVIDENCE = ("closure_20261204/test_eb20_constraint_decomposition.py::"
                 "test_weighted_tie_concentration_matches_herfindahl_reference")


def herfindahl(weights_i, s_i: float) -> float:
    return math.fsum((w / s_i) ** 2 for w in weights_i)


def compute(graph: dict, ego_indices, parameters: dict, frozen: dict, kind: str) -> list[dict]:
    C.check_parameters(parameters, frozen)
    payload = graph[C.DOMAIN_INPUTS_KEY][kind]
    weights, strength = payload["weights"], payload["strength"]
    degree, ids = graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        if degree[i] == 0:
            rows.append({"node_id": ids[i], "degree": 0, "strength": 0.0, "tie_concentration": None,
                         "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        rows.append({"node_id": ids[i], "degree": degree[i], "strength": strength[i],
                     "tie_concentration": herfindahl(weights[i], strength[i]), "undefined_reason": None})
    return rows


def _native_star(weights_i):
    import numpy as np

    k = len(weights_i)
    A = np.zeros((k + 1, k + 1), dtype=np.float64)
    for t, w in enumerate(weights_i, start=1):
        A[0, t] = A[t, 0] = w
    return A


def oracle(graph: dict, rows: list[dict], kind: str, sample_seed: int) -> dict:
    """(1) recount weights from raw incidence (or synthetic teams); (2) native tie_concentration_effect on the
    exact ego-star reduction; (3) closed-form identity H = 1/k + k*Var_pop(p) (Johnson & Sasson 2026, O_j = 1)."""
    import numpy as np

    native = C.load_native("native_eb20_constraint_decomposition")
    payload = graph[C.DOMAIN_INPUTS_KEY][kind]
    weights, strength = payload["weights"], payload["strength"]
    degree = graph["degree"]
    counts, frac = C.recount_pairs(payload, graph["node_ids"])
    reference = {k: float(v) for k, v in counts.items()} if kind == "tie_counts" else frac
    weight_err = math.inf if set(reference) != set(payload["pair_weight"]) else max(
        (abs(payload["pair_weight"][k] - v) / max(1.0, abs(v)) for k, v in reference.items()), default=0.0)
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(1 for i in isolates
                      if by_index[i]["tie_concentration"] is not None or by_index[i]["undefined_reason"] != "ISOLATE_UNDEFINED")
    max_native = max_identity = 0.0
    for i in egos:
        observed = by_index[i]["tie_concentration"]
        expected = float(native.tie_concentration_effect(_native_star(weights[i]))[0])
        max_native = max(max_native, C.abs_err(observed, expected))
        p = np.asarray(weights[i], dtype=np.float64) / strength[i]
        identity = 1.0 / degree[i] + degree[i] * float(np.var(p))
        max_identity = max(max_identity, C.abs_err(observed, identity))
    max_err = max(max_native, max_identity, weight_err)
    ok = max_err <= TOLERANCE and isolate_bad == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "incidence recount of weights + native tie_concentration_effect on exact ego-star reduction "
                           "+ closed-form 1/k + k*Var(p) identity",
                           {"selection": selection, "weight_pairs_recounted": len(reference),
                            "weight_recount_max_rel_error": weight_err, "native_checked": len(egos),
                            "native_max_abs_error": max_native, "identity_max_abs_error": max_identity,
                            "isolates_checked": len(isolates), "isolate_convention_failures": isolate_bad})


def estimate(graph: dict) -> dict:
    return C.estimate(graph, oracle="egonet", weighted=True)
