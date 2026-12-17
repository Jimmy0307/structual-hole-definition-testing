"""Plugin: JS_seven_count_O1 (Johnson & Sasson 2026, Strategy Science, Equation (4) [PDF p. 6] and Table 2 [PDF p. 7];
constraint Eqs. (1)-(2), endnotes 4-5), O_j = 1, integer co-assignment count tie weights.

C_i = T1 + ... + T7 with p_ij = w_ij / s_i normalised over each node's WHOLE-network ties (endnote 5):
  T1 inverse degree            = sum_j O_j / k^2                      = 1/k
  T2 tie heterogeneity         = Var_pop(p_ij) * sum_j O_j            = k Var_pop(p)
  T3 Cov(TS&C)                 = k Cov(O_j, p_ij^2)                   = 0  (O_j = 1)
  T4 balanced triadic closure  = 2 sum_{j != q} O_j p_ij p_iq p_qj
  T5 indirect triadic closure  = sum_{j != q} O_q p_ij^2 p_jq^2
  T6 shadow ego closure        = sum_{j,q,h distinct, q not adj h} O_j p_iq p_qj p_ih p_hj
  T7 weighted quadriad closure = sum_{j,q,h distinct, q adj h}     O_j p_iq p_qj p_ih p_hj
Population moments (divisor k) are required by the source identity T1 + T2 (+T3) = sum_j p_ij^2 (Table 2 text, p. 5).
w_ij = shared_patent_count of the frozen PROJECTION_EDGES.parquet (method id "count"; registry applicability
"count-weighted O=1"; native receipt PASS_FULL_2016_ASSIGNEE_COUNT_WEIGHTED_JS_O_EQUALS_1).
Boundary: k = 0 -> all terms None (T1 = 1/k undefined); k = 1 -> T1 = 1, others 0 (source p. 5: "Inverse degree
achieves its maximum, 1.0, when ego has only one alter. In that case, constraint is equal to inverse degree").
Native: revision_20261203/weighted_js.py::decompose(g, i) (registry family code sha256 7ea0d213...).
Eligibility: methods_decisions/REGISTRY_ADDENDUM_P3.csv only (original registry row unchanged).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p3_addendum_common as A  # noqa: E402

METHOD_ID = "JS_seven_count_O1"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVE_NAMES = ("weighted_js",)
NATIVE_FUNCTION = "weighted_js.decompose(g, i)"
INPUT_KIND = "tie_counts"
INPUT_WHAT = "tie_counts:shared_patent_count(PROJECTION_EDGES.parquet)"
DOMAIN = {**C.DOMAIN_BINARY, "requires": [INPUT_WHAT], "tie_weight_source": "shared_patent_count"}
PARAMETERS = {
    "formula_version": "JOHNSON_SASSON_2026_EQ4_TABLE2_SEVEN_TERMS",
    "O_j": 1,
    "tie_weight": "shared_patent_count_integer_unrescaled",
    "p_normalization": "whole_network_strength_endnote5",
    "within_ego_moments": "population_divisor_k",
    "isolate_semantics": "undefined_null",
}
SOURCE = A.source_block(
    METHOD_ID, NATIVE_NAMES, "JS26_constraint;JS26_seven_term",
    "Equation (4) (PDF p. 6), Table 2 (PDF p. 7), Equations (1)-(2), endnotes 4-5",
    "Count-weighted O=1 seven-term decomposition; terms sum to E&B20 count-weighted Burt constraint.", NATIVE_FUNCTION)
TERMS = ("t1", "t2", "t3", "t4", "t5", "t6", "t7")
OUTPUT_COLUMNS = ["node_id", "degree", "strength", *TERMS, "terms_sum", "undefined_reason"]
TOLERANCE = 1e-12


def attach_domain_inputs(graph: dict, window_id: str) -> dict:
    try:
        payload = C.load_tie_counts(graph, window_id)
    except KeyError:
        return dict(graph)
    return C.attach_weights(graph, payload)


def domain_check(graph: dict) -> list[str]:
    failures = A.binary_domain_failures(graph, NATIVE_NAMES)
    return failures or C.weighted_failures(graph, INPUT_KIND, INPUT_WHAT)


def _local_dict(graph: dict, i: int) -> dict:
    """Every weight decompose(g, i) reads: rows of ego and of each alter (whole-network ties)."""
    adjacency = graph["adjacency"]
    weights = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]["weights"]
    return {v: dict(zip(adjacency[v], weights[v])) for v in (i, *adjacency[i])}


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    native = A.load_root_native("weighted_js")
    strength = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]["strength"]
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        if degree[i] == 0:
            rows.append({"node_id": ids[i], "degree": 0, "strength": 0.0, **{t: None for t in TERMS},
                         "terms_sum": None, "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        terms = [float(x) for x in native.decompose(_local_dict(graph, i), i)]
        rows.append({"node_id": ids[i], "degree": degree[i], "strength": strength[i],
                     **dict(zip(TERMS, terms)), "terms_sum": math.fsum(terms), "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def matrix_terms(graph: dict, i: int) -> list[float]:
    """Independent numpy evaluation of Table 2 (O_j = 1) for ego i."""
    import numpy as np

    adjacency = graph["adjacency"]
    payload = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]
    weights, strength = payload["weights"], payload["strength"]
    alters = list(adjacency[i])
    k = len(alters)
    pos = {v: t for t, v in enumerate(alters)}
    a = np.asarray(weights[i], dtype=np.float64) / strength[i]
    M = np.zeros((k, k))
    B = np.zeros((k, k))
    for q in alters:
        for x, w in zip(adjacency[q], weights[q]):
            if x in pos:
                M[pos[q], pos[x]] = w / strength[q]
                B[pos[q], pos[x]] = 1.0
    X = a[:, None] * M                       # X[q, j] = p_iq p_qj
    t4 = 2.0 * float(a @ X.sum(axis=0))
    t5 = float((X * X).sum())
    t7 = float((X * (B @ X)).sum())
    t6 = float((X.sum(axis=0) ** 2).sum()) - t5 - t7
    return [1.0 / k, k * float(np.var(a)), 0.0, t4, t5, t6, t7]


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    """(1) weights recounted from raw incidence; (2) independent numpy Table-2 evaluation of all seven terms;
    (3) sum of terms equals native constraint_count (closure_20261204) on the exact valued local reduction."""
    burt = C.load_native("native_burt_constraint_methods")
    payload = graph[C.DOMAIN_INPUTS_KEY][INPUT_KIND]
    weights, strength = payload["weights"], payload["strength"]
    adjacency, degree = graph["adjacency"], graph["degree"]
    counts, _ = C.recount_pairs(payload, graph["node_ids"])
    weight_err = math.inf if set(counts) != set(payload["pair_weight"]) else max(
        (abs(payload["pair_weight"][k] - v) for k, v in counts.items()), default=0.0)
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    iso_bad = sum(1 for i in isolates
                  if any(by_index[i][t] is not None for t in TERMS) or by_index[i]["undefined_reason"] != "ISOLATE_UNDEFINED")
    max_terms = max_sum = 0.0
    n_sum = 0
    for i in egos:
        row = by_index[i]
        expected = matrix_terms(graph, i)
        max_terms = max(max_terms, *(C.abs_err(row[t], e) for t, e in zip(TERMS, expected)))
        if degree[i] <= C.NATIVE_ORACLE_MAX_DEGREE:
            Mx = C.native_local_weighted_matrix(adjacency, weights, strength, i)
            max_sum = max(max_sum, C.abs_err(row["terms_sum"], burt.constraint_count(Mx)[0]))
            n_sum += 1
    max_err = max(max_terms, max_sum, weight_err)
    ok = max_err <= TOLERANCE and iso_bad == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "incidence recount + independent numpy Table-2 terms + native constraint_count sum identity",
                           {"selection": selection, "terms_checked": len(egos), "terms_max_abs_error": max_terms,
                            "sum_identity_checked": n_sum, "sum_identity_max_abs_error": max_sum,
                            "weight_recount_max_abs_error": weight_err, "isolates_checked": len(isolates),
                            "isolate_convention_failures": iso_bad})


def estimate_work(graph: dict) -> dict:
    return C.estimate(graph, oracle="native_local", weighted=True)
