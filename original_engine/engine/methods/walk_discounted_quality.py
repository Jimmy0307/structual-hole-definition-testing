"""Plugin: walk_discounted_quality (Borgatti & Everett 2026 "Beyond Constraint", App. B "Walk-discounted quality",
PDF pp. 26-27; Sec. 5.2 aggregation PDF p. 19).  RESEARCHER_DECISIONS_P4.md R1-Q3 (Option 1).

  r_ab(beta) = sum_{m>=2} beta^(m-2) (A^m)_ab = [A^2 (I - beta A)^-1]_ab, A = adjacency with ego deleted,
  0 < beta < 1/lambda_1 (lambda_1 of the ego-deleted adjacency);  q_ab = 1 / (1 + r_ab).
  Q = mean of q over ego's brokered pairs (Sec. 5.2), PQ = sum; Q undefined at P = 0, PQ = 0 (empty sum).
  beta = 0.5 / rho(A_full) per network x window (R1-Q3 primary analyst-defined setting, NOT a source parameter; scores
  are not directly comparable across networks).  Before computing an ego: beta * (rho(A_C) + err) < 1 is verified, C =
  the ego's component (rho(A_-ego) <= rho(A_C) by Cauchy interlacing).  rho(A_full) = 0 (no edge) -> beta = None, no
  division; every ego then has P = 0 (native: empty gap set -> quality 0, no beta used).  0.9/rho is future
  sensitivity, not built.

Native: implementation_inventory_20261204/walk_discounted_quality.py::walk_discounted_open_gap_quality (sha256
1d913a58...): per ego, sparse LU of (I - beta A_-ego), r = A_-ego^2 (I - beta A_-ego)^-1 on the gap columns.
compute_chunk uses the exact identity r_ab = [(I - beta A_-i)^-1]_ab / beta^2 (a != b non-adjacent) with the
principal-submatrix inverse of W = (I - beta A_C)^-1 (one factorisation per component instead of one per ego); the
native clamp (r < -1e-10 raises, else max(0, r)), gap order and accumulation are kept.
Oracle: the NATIVE function itself on the ego's component (per-ego factorisation and per-ego spectral check) for the
selected egos with component <= NATIVE_ORACLE_MAX_COMPONENT (120 s budget), then an independent per-ego dense LAPACK
solve on the ego-deleted component (<= 4000 nodes, 300 s), and an independent Neumann-series evaluation (truncation
below 1e-17 relative) for egos in larger components (600 s); P / isolate conventions on all rows; FAIL unless the
checked units reach min(2000, rows) (harness oracle_min_units).
Binary undirected one-mode layers only.  Eligibility only through a P4 candidate addendum after independent audit.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_pathfam_common as K  # noqa: E402
import _p4_pathfam_estimate as E  # noqa: E402
import _p4_pathfam_paths as PP  # noqa: E402

METHOD_ID = "walk_discounted_quality"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVES = ("walk_discounted_quality",)
DOMAIN = K.domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "BCON26_APPB_WALK_DISCOUNTED_Q_EQ_1_OVER_1_PLUS_R",
    "beta_rule": "beta = c / rho(A_full) per network x window; rho(A_full) = largest eigenvalue of the window adjacency",
    "beta_c": 0.5,
    "beta_role": "PRIMARY_ANALYST_DEFINED_R1Q3 (not a fixed parameter of the source; not cross-network comparable)",
    "convergence_check": "beta * rho(A_minus_ego) < 1 verified per ego before computing via rho(A_minus_ego) <= rho(A_component) + error bound",
    "rho_full_zero": "beta undefined (no division); all egos have P = 0",
    "aggregation": "Q = mean of q over brokered pairs (BCON26 Sec. 5.2); PQ = sum of q; Q undefined at P = 0",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BCON26_walk_discounted",
    "App. B 'Walk-discounted quality' (PDF pp. 26-27); Sec. 5.2 (PDF p. 19) Q = mean of q_ij", K.BCON26_PDF,
    "R1-Q3", "walk_discounted_quality.walk_discounted_open_gap_quality(adjacency, ego, beta)['walk_discounted_quality']",
    "EXACT_ALGEBRAIC_EQUIVALENT:_p4_pathfam_paths.walk_row (principal-submatrix inverse); native executed in oracle",
    "Binary one-mode layers; beta = 0.5/rho(A_full) only (R1-Q3); 0.9/rho not built.")
OUTPUT_COLUMNS = ["node_id", "degree", "P", "beta", "rho_full", "beta_rho_minus_ego_upper_bound", "PQ_walk", "Q_walk",
                  "undefined_reason"]
TOLERANCE = 1e-9          # relative (stated in advance): LU / series rounding, observed <= 1e-14 on small graphs
NATIVE_ORACLE_MAX_COMPONENT = 4000
NATIVE_ORACLE_SECONDS = 120.0
DENSE_ORACLE_MAX_COMPONENT = 4000
DENSE_ORACLE_SECONDS = 300.0
MIN_ORACLE_UNITS = 2000           # harness oracle_min_units (shb_config); checked units must reach min(2000, rows)
SERIES_ORACLE_SECONDS = 600.0
SERIES_REL_STOP = 1e-17


def domain_check(graph: dict) -> list[str]:
    return K.domain_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    failures = K.native_failures(NATIVES)  # hash gate on every call path
    if failures:
        raise ImportError(";".join(failures))
    c = PARAMETERS["beta_c"]
    return [PP.walk_row(graph, i, c) for i in C.check_ego_indices(graph, ego_indices)]


def graph_level(graph: dict, parameters: dict) -> None:
    return None


# --------------------------------------------------------------------------------------------------- oracle

def _component_minus_ego(graph: dict, i: int):
    _, labels, members = K.components(graph)
    comp = members[labels[i]]
    A = K.csr(graph)
    return A[comp][:, comp].tocsr(), {int(v): t for t, v in enumerate(comp.tolist())}


def native_reference(graph: dict, i: int, beta: float) -> float:
    native = K.load_native("walk_discounted_quality")
    Ac, local = _component_minus_ego(graph, i)
    out = native.walk_discounted_open_gap_quality(Ac, local[i], beta, max_nodes=Ac.shape[0])
    return float(out["walk_discounted_quality"])


def dense_reference(graph: dict, i: int, beta: float) -> float:
    """Independent: per ego, dense LAPACK solve (I - beta A_-i) X = A_-i^2 E_gaps on the ego-deleted component
    (no principal-submatrix identity, no sparse LU); native clamp convention."""
    import numpy as np

    Ac, local = _component_minus_ego(graph, i)
    keep = np.ones(Ac.shape[0], dtype=bool)
    keep[local[i]] = False
    Am = Ac[keep][:, keep].toarray()
    pos = np.cumsum(keep) - 1
    g = K.set_graph(graph)
    alters = sorted(g[i])
    gaps = [(a, b) for x, a in enumerate(alters) for b in alters[x + 1:] if b not in g[a]]
    cols = sorted({b for _, b in gaps})
    col_of = {b: t for t, b in enumerate(cols)}
    idx = [int(pos[local[b]]) for b in cols]
    Y = Am @ Am[:, idx]
    X = np.linalg.solve(np.eye(Am.shape[0]) - beta * Am, Y)
    total = 0.0
    for a, b in gaps:
        r = float(X[pos[local[a]], col_of[b]])
        if r < -1e-10:
            raise ValueError("WALK_DENSE_REFERENCE_NEGATIVE_R")
        total += 1.0 / (1.0 + max(0.0, r))
    return total


def series_reference(graph: dict, i: int, beta: float) -> float:
    """Independent: r_ab = sum_{m>=2} beta^(m-2) (A_-i^m)_ab by repeated sparse products (no matrix inverse)."""
    import numpy as np

    Ac, local = _component_minus_ego(graph, i)
    keep = np.ones(Ac.shape[0], dtype=bool)
    keep[local[i]] = False
    Am = Ac[keep][:, keep].tocsr()
    pos = np.cumsum(keep) - 1
    g = K.set_graph(graph)
    alters = sorted(g[i])
    gaps = [(a, b) for x, a in enumerate(alters) for b in alters[x + 1:] if b not in g[a]]
    cols = sorted({b for _, b in gaps})
    col_of = {b: t for t, b in enumerate(cols)}
    X = np.zeros((Am.shape[0], len(cols)))
    for t, b in enumerate(cols):
        X[pos[local[b]], t] = 1.0
    term = np.asarray(Am.dot(np.asarray(Am.dot(X))))       # A^2 e_b
    acc = term.copy()
    while True:
        term = beta * np.asarray(Am.dot(term))
        acc += term
        if not np.abs(term).max(initial=0.0) > SERIES_REL_STOP * max(1.0, np.abs(acc).max(initial=0.0)):
            break
    total = 0.0
    for a, b in gaps:
        r = max(0.0, float(acc[pos[local[a]], col_of[b]]))
        total += 1.0 / (1.0 + r)
    return total


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import random

    c = PARAMETERS["beta_c"]
    prep = PP.walk_prepare(graph, c)
    beta, spectrum = prep["beta"], prep["spectrum"]
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)
    beta_ok = all(by_index[i]["beta"] == beta for i in by_index)
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(0 if (by_index[i]["P"] == 0 and by_index[i]["Q_walk"] is None and by_index[i]["PQ_walk"] == 0.0)
                      else 1 for i in isolates)
    p_bad, zero_bad, bound_bad = 0, 0, 0
    with_gaps = []
    for i in egos:
        row = by_index[i]
        P = K.gap_count(graph, i)
        p_bad += int(row["P"] != P)
        if P == 0:
            zero_bad += int(not (row["PQ_walk"] == 0.0 and row["Q_walk"] is None))
        else:
            with_gaps.append(i)
            bound = row["beta_rho_minus_ego_upper_bound"]
            bound_bad += int(not (isinstance(bound, float) and bound < 1.0))
    _, labels, members = K.components(graph)
    order = list(with_gaps)
    random.Random(sample_seed + 59).shuffle(order)
    order.sort(key=lambda i: members[labels[i]].size > NATIVE_ORACLE_MAX_COMPONENT)   # stable: small components first
    max_err, native_checked, dense_checked, series_checked, unchecked = 0.0, 0, 0, 0, 0
    t_native = t_dense = t_series = 0.0
    for i in order:
        size = members[labels[i]].size
        if size <= NATIVE_ORACLE_MAX_COMPONENT and t_native < NATIVE_ORACLE_SECONDS:
            t0 = time.perf_counter()
            expected = native_reference(graph, i, beta)
            t_native += time.perf_counter() - t0
            native_checked += 1
        elif size <= DENSE_ORACLE_MAX_COMPONENT and t_dense < DENSE_ORACLE_SECONDS:
            t0 = time.perf_counter()
            expected = dense_reference(graph, i, beta)
            t_dense += time.perf_counter() - t0
            dense_checked += 1
        elif t_series < SERIES_ORACLE_SECONDS:
            t0 = time.perf_counter()
            expected = series_reference(graph, i, beta)
            t_series += time.perf_counter() - t0
            series_checked += 1
        else:
            unchecked += 1
            continue
        row = by_index[i]
        max_err = max(max_err, K.rel_err(row["PQ_walk"], expected), K.rel_err(row["Q_walk"], expected / row["P"]))
    checked = len(egos) - unchecked + len(isolates)
    required = min(MIN_ORACLE_UNITS, len(rows))
    ok = (coverage_ok and beta_ok and isolate_bad == 0 and p_bad == 0 and zero_bad == 0 and bound_bad == 0
          and max_err <= TOLERANCE and checked >= required
          and (native_checked > 0 or not with_gaps))
    per = spectrum["per_component"]
    return C.oracle_result(ok, checked, max_err, TOLERANCE,
                           "native walk_discounted_open_gap_quality (per-ego LU, per-ego spectral check) on the ego's "
                           "component + independent per-ego dense LAPACK solve (components <= 4000) + independent Neumann "
                           "series for larger components (all time-budgeted); independent "
                           "P count and P = 0 / isolate conventions on every selected ego", {
                               "selection": selection, "layer": L.graph_layer(graph), "egos_with_gaps": len(with_gaps),
                               "native_checked": native_checked, "dense_checked": dense_checked,
                               "dense_seconds": round(t_dense, 3), "series_checked": series_checked,
                               "required_checked_units": required,
                               "unchecked_budget": unchecked, "native_seconds": round(t_native, 3),
                               "series_seconds": round(t_series, 3), "isolates_checked": len(isolates),
                               "isolate_convention_failures": int(isolate_bad), "P_mismatches": int(p_bad),
                               "zero_P_convention_failures": int(zero_bad), "convergence_bound_failures": int(bound_bad),
                               "row_coverage_and_degree_ok": bool(coverage_ok), "beta_column_consistent": bool(beta_ok),
                               "beta": beta, "beta_c": c, "rho_full": spectrum["rho_full"],
                               "rho_full_error_bound": spectrum["rho_full_error_bound"],
                               "rho_full_method": spectrum["rho_full_method"], "spectral_method": spectrum["method"],
                               "rho_full_component_size": spectrum["rho_full_component_size"],
                               "max_beta_rho_component_upper_bound": max(
                                   [beta * (s["rho"] + s["error_bound"]) for s in per.values()], default=None)
                               if beta is not None else None,
                               "parameter_sha256": K.canonical_sha256(PARAMETERS),
                               "network_fingerprint_sha256": graph.get("network_fingerprint_sha256")})


def estimate_work(graph: dict) -> dict:
    return E.estimate(graph, METHOD_ID)
