"""Plugin: covariance_variance_attribution (researcher decision R2-Q4, 2026-12-09).

Per window, population = egos with degree >= 2 whose seven JS7 terms T1..T7 are all valid (finite, not None).
Frozen JS7 grouping (Johnson & Sasson 2026, Strategy Science): D = T1 + T2 + T3 ("dyadic terms", Eq. (4)'s first
three terms, PDF p. 9), S = T4 + T5 + T6 + T7 ("structural terms, terms 4-7", PDF p. 7); C = D + S = Burt constraint.
    Var(C) = Var(D) + Var(S) + 2 Cov(D, S)       (population moments, ddof = 0)
shares = component / Var(C); Var(C) = 0 -> every share null (shares_null_reason); the identity residual
Var(C) - (Var(D) + Var(S) + 2Cov) is stored and must be within 1e-12 + 1e-9 Var(C).
JS7 dependency (R2-Q4): the terms are RECOMPUTED in-cell with the exact port of metrics_v2.score (the same code path as
the JS_seven_binary_O1 plugin, _p4_c1b_common.port_js).  The binary O_j = 1 variant is the frozen JS7 on every layer:
on assignee_projection the queue's JS_seven_binary_O1 rows are REUSE_ACCEPTED = the P0 NODE_LEVEL_CORE js1..js7 /
JS7_valid columns, and the oracle requires every recomputed node to equal those accepted values within the JS7
tolerance K.TOL_ABS = 1e-12 (last-ulp differences from set iteration order are expected and counted); on the
CPC layers no accepted JS7 output exists yet (the JS_seven_binary_O1 CPC cells are not run), so recomputation is the
only route and does not wait for them.  JS_seven_count_O1 (count-weighted) would be a separate sensitivity set.
Binary consequence (Eq. (5)): T2 = T3 = 0, so D = T1 = 1/k and Var(D) = Var(1/k) over the population.
Output (graph mode, one table per cell): one row per node (unit_id "node:<id>": degree, t1..t7, D, S, C,
in_population, exclusion_reason) + one window row (unit_id "window:<window_id>": counts, coverage, moments, shares,
7x7 term covariance matrix, graph fingerprint, parameter hash).  Native reference: build_js_covariance_audit.py (np.cov
ddof=0 of js1..js7, populations nonisolates/degree_ge2), sha256 f7c04655...; oracle: independent np.cov 7x7 block sums,
sparse JS7 reference terms on selected egos, JS7 algebraic identity T1+..+T7 = Burt constraint (independent sparse
Burt, R2-Q4(10)), exact metrics_v2.score parity.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_c1b_common as K  # noqa: E402
import _p4_c1b_estimate as E  # noqa: E402
import _p4_descbetw_common as D  # noqa: E402

METHOD_ID = "covariance_variance_attribution"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
NATIVES = ("metrics_v2", "build_js_covariance_audit")
LAYERS = (D.ASSIGNEE, *D.CPC_ONE_MODE)
DOMAIN = D.one_mode_domain(LAYERS)
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
TERMS = ("t1", "t2", "t3", "t4", "t5", "t6", "t7")
DYADIC, STRUCTURAL = TERMS[:3], TERMS[3:]
PARAMETERS = {
    "formula_version": "VAR_C_EQ_VAR_D_PLUS_VAR_S_PLUS_2COV_JS26_GROUPING_T1_T3_VS_T4_T7",
    "js7_variant": "JS_seven_binary_O1 (Eq. (5), O_j = 1) recomputed in-cell by the metrics_v2 exact port",
    "grouping": {"D": list(DYADIC), "S": list(STRUCTURAL)},
    "population": "degree_ge_2_and_all_seven_terms_finite",
    "ddof": 0,
    "zero_total_variance": "shares_null",
    "identity_tolerance": "1e-12 + 1e-9 * Var(C)",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="Researcher decision R2-Q4; Johnson & Sasson (2026) Eq. (4)/(5), Table 2 (dyadic terms 1-3, PDF "
                   "p. 9; structural terms 4-7, PDF p. 7; p4_lane_c/methods/work/js26.txt); variance of a sum",
    definition="Var(C) = Var(D) + Var(S) + 2Cov(D,S), D = T1+T2+T3, S = T4..T7, population moments ddof = 0 over "
               "degree >= 2 egos with all terms valid; Var(C) = 0 -> shares null",
    applies_to="one_mode_undirected_binary projections (assignee/CPC_subclass/CPC_group); window-level summary + "
               "node-level term table",
    native_function="metrics_v2.score js1..js7; build_js_covariance_audit (np.cov ddof=0)",
    binding="EXACT_PORT:_p4_c1b_common.port_js + numpy population moments",
    notes="JS7 binary recomputed in-cell; assignee rows must equal the accepted P0 core js1..js7 within 1e-12 (oracle).",
    role="DECOMPOSITION_DIAGNOSTIC_OF_JS7_CONSTRAINT_NOT_A_NEW_STRUCTURAL_HOLE_MEASURE", decision_items="R2-Q4")
NODE_COLUMNS = ["node_id", "degree", *TERMS, "D_dyadic", "S_structural", "C_total", "in_population", "exclusion_reason"]
WINDOW_COLUMNS = ["window_id", "n_all_egos", "n_isolates", "n_degree1", "n_degree_ge2", "n_analysed",
                  "n_excluded_term_invalid", "coverage_of_degree_ge2", "coverage_of_all", "mean_D", "mean_S",
                  "var_D", "var_S", "two_cov_DS", "var_total_direct", "var_sum_components", "identity_residual",
                  "identity_tolerance", "identity_ok", "share_D", "share_S", "share_two_cov", "shares_null_reason",
                  "term_covariance_matrix_json", "graph_fingerprint_sha256", "parameter_sha256"]
OUTPUT_COLUMNS = ["unit_id", "row_kind", *NODE_COLUMNS, *WINDOW_COLUMNS]
TOLERANCE = 1e-9
_EMPTY = dict.fromkeys(OUTPUT_COLUMNS)


def domain_check(graph: dict) -> list[str]:
    return D.one_mode_failures(graph, DOMAIN, NATIVES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    raise ValueError("GRAPH_LEVEL_METHOD_USE_graph_level")


def _valid(terms) -> bool:
    return terms is not None and all(x is not None and math.isfinite(x) for x in terms)


def node_table(graph: dict) -> list[dict]:
    D.load_native("metrics_v2")
    g = K.set_graph(graph)
    rows = []
    for i, node in enumerate(graph["node_ids"]):
        k = graph["degree"][i]
        terms = K.port_js(g, i)
        valid = _valid(terms)
        reason = ("DEGREE_0_ISOLATE" if k == 0 else "DEGREE_1" if k == 1
                  else None if valid else "JS7_TERM_INVALID")
        row = {**_EMPTY, "unit_id": f"node:{node}", "row_kind": "node", "node_id": node, "degree": k,
               "in_population": reason is None, "exclusion_reason": reason}
        if terms is not None:
            row.update(zip(TERMS, terms))
            if valid:
                row.update(D_dyadic=math.fsum(terms[:3]), S_structural=math.fsum(terms[3:]), C_total=math.fsum(terms))
        rows.append(row)
    return rows


def moments(Dv, Sv, Cv) -> dict:
    """Population (ddof = 0) moments and the identity check; shares null when Var(C) = 0."""
    import numpy as np

    if Dv.size == 0:
        return {"mean_D": None, "mean_S": None, "var_D": None, "var_S": None, "two_cov_DS": None,
                "var_total_direct": None, "var_sum_components": None, "identity_residual": None,
                "identity_tolerance": None, "identity_ok": None, "share_D": None, "share_S": None,
                "share_two_cov": None, "shares_null_reason": "EMPTY_POPULATION"}
    var_d, var_s, var_c = float(np.var(Dv)), float(np.var(Sv)), float(np.var(Cv))
    two_cov = 2.0 * float(np.mean((Dv - Dv.mean()) * (Sv - Sv.mean())))
    comp = math.fsum([var_d, var_s, two_cov])
    tol = 1e-12 + 1e-9 * abs(var_c)
    out = {"mean_D": float(Dv.mean()), "mean_S": float(Sv.mean()), "var_D": var_d, "var_S": var_s,
           "two_cov_DS": two_cov, "var_total_direct": var_c, "var_sum_components": comp,
           "identity_residual": var_c - comp, "identity_tolerance": tol, "identity_ok": abs(var_c - comp) <= tol}
    if var_c == 0.0:
        return {**out, "share_D": None, "share_S": None, "share_two_cov": None,
                "shares_null_reason": "TOTAL_VARIANCE_ZERO"}
    return {**out, "share_D": var_d / var_c, "share_S": var_s / var_c, "share_two_cov": two_cov / var_c,
            "shares_null_reason": None}


def parameter_sha256(parameters: dict) -> str:
    """Same canonical JSON as harness shb_io.canonical_sha256 (sorted keys, compact, ensure_ascii False, no NaN)."""
    import hashlib

    blob = json.dumps(parameters, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def graph_fingerprint(graph: dict) -> str | None:
    """Sidecar network fingerprint / receipt hash, else the P0 window's verified edge-file hash (assignee)."""
    for key in ("network_fingerprint_sha256", "network_receipt_sha256"):
        if graph.get(key):
            return str(graph[key])
    if graph.get("network_layer") == D.ASSIGNEE and graph.get("window_id"):
        from _bridge_cooc_window_inputs import WINDOW_INPUTS

        spec = WINDOW_INPUTS.get(graph["window_id"])
        return spec["files"]["pair_counts"]["sha256"] if spec else None
    return None


def window_row(graph: dict, nodes: list[dict], parameters: dict) -> dict:
    import numpy as np

    pop = [r for r in nodes if r["in_population"]]
    deg = [r["degree"] for r in nodes]
    n_ge2 = sum(1 for k in deg if k >= 2)
    T = np.asarray([[r[t] for t in TERMS] for r in pop], dtype=np.float64).reshape(-1, 7)
    Dv = np.asarray([r["D_dyadic"] for r in pop], dtype=np.float64)
    Sv = np.asarray([r["S_structural"] for r in pop], dtype=np.float64)
    Cv = np.asarray([r["C_total"] for r in pop], dtype=np.float64)
    cov = np.atleast_2d(np.cov(T, rowvar=False, ddof=0)).tolist() if pop else None
    window = graph.get("window_id")
    return {**_EMPTY, "unit_id": f"window:{window}", "row_kind": "window", "window_id": window,
            "n_all_egos": len(nodes), "n_isolates": deg.count(0), "n_degree1": deg.count(1), "n_degree_ge2": n_ge2,
            "n_analysed": len(pop), "n_excluded_term_invalid": n_ge2 - len(pop),
            "coverage_of_degree_ge2": len(pop) / n_ge2 if n_ge2 else None,
            "coverage_of_all": len(pop) / len(nodes) if nodes else None, **moments(Dv, Sv, Cv),
            "term_covariance_matrix_json": json.dumps(cov, separators=(",", ":")) if cov is not None else None,
            "graph_fingerprint_sha256": graph_fingerprint(graph), "parameter_sha256": parameter_sha256(parameters)}


def graph_level(graph: dict, parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    nodes = node_table(graph)
    return [*nodes, window_row(graph, nodes, parameters)]


def _close(a, b) -> float:
    if a is None or b is None:
        return 0.0 if a is None and b is None else math.inf
    return abs(a - b) / max(1.0, abs(b))


def _independent_window(nodes_by_index: dict, degree) -> dict:
    """Independent window moments: population from degree + term validity, np.cov(ddof=0) 7x7 block sums."""
    import numpy as np

    pop = [i for i in sorted(nodes_by_index) if degree[i] >= 2 and _valid([nodes_by_index[i][t] for t in TERMS])]
    T = np.asarray([[nodes_by_index[i][t] for t in TERMS] for i in pop], dtype=np.float64).reshape(-1, 7)
    if not pop:
        return {"n_analysed": 0, "var_D": None, "var_S": None, "two_cov_DS": None, "var_total_direct": None}
    M = np.atleast_2d(np.cov(T, rowvar=False, ddof=0))
    return {"n_analysed": len(pop), "var_D": float(M[:3, :3].sum()), "var_S": float(M[3:, 3:].sum()),
            "two_cov_DS": float(2.0 * M[:3, 3:].sum()), "var_total_direct": float(M.sum())}


def accepted_js7_parity(graph: dict, by_index: dict) -> dict:
    """assignee_projection only: every node's recomputed t1..t7 vs the ACCEPTED P0 NODE_LEVEL_CORE js1..js7
    (queue JS_seven_binary_O1 assignee rows = REUSE_ACCEPTED), sha256-verified, exact equality; population vs
    JS7_valid & degree >= 2.  CPC layers have no accepted JS7 output (nothing to compare)."""
    import pyarrow.parquet as pq

    if graph.get("network_layer") != D.ASSIGNEE:
        return {"accepted_js7_parity": "NOT_APPLICABLE_NO_ACCEPTED_JS7_ON_LAYER"}
    from _bridge_cooc_window_inputs import WINDOW_INPUTS

    spec = WINDOW_INPUTS.get(graph.get("window_id"))
    if spec is None:
        return {"accepted_js7_parity": "WINDOW_NOT_IN_FROZEN_INPUTS", "accepted_js7_mismatches": 1}
    rec = spec["files"]["marginals"]
    if D.sha256_file(rec["path"]) != rec["sha256"]:
        return {"accepted_js7_parity": "SHA256_MISMATCH", "accepted_js7_mismatches": 1}
    t = pq.read_table(rec["path"], columns=["node_id", "degree", "JS7_valid", *[f"js{n}" for n in range(1, 8)]])
    cols = {c: t.column(c).to_pylist() for c in t.column_names}
    pos = {v: i for i, v in enumerate(graph["node_ids"])}
    bad = flag_bad = bitwise_diff = 0
    max_err = 0.0
    for r, node in enumerate(cols["node_id"]):
        row = by_index[pos[node]]
        if row["degree"] == 0:
            continue
        accepted = [cols[f"js{n}"][r] for n in range(1, 8)]
        errs = [C.abs_err(b, a) for a, b in zip(accepted, (row[x] for x in TERMS))]
        err = max(errs)
        max_err = max(max_err, err)
        bad += int(not err <= K.TOL_ABS)
        bitwise_diff += int(err != 0.0)
        flag_bad += int(bool(row["in_population"]) != (bool(cols["JS7_valid"][r]) and cols["degree"][r] >= 2))
    return {"accepted_js7_parity": "CHECKED", "accepted_js7_rows": len(cols["node_id"]),
            "accepted_js7_mismatches": bad + flag_bad, "accepted_js7_value_mismatches": bad,
            "accepted_js7_population_flag_mismatches": flag_bad, "accepted_js7_max_abs_error": max_err,
            "accepted_js7_tolerance": K.TOL_ABS, "accepted_js7_rows_not_bitwise_equal": bitwise_diff,
            "accepted_js7_source": rec["path"]}


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    degree = graph["degree"]
    windows = [r for r in rows if r["row_kind"] == "window"]
    nodes = [r for r in rows if r["row_kind"] == "node"]
    by_index = C.index_rows(graph, nodes, "node_id")
    coverage_ok = len(windows) == 1 and len(by_index) == len(degree) and all(
        by_index[i]["degree"] == degree[i] for i in by_index)
    if not coverage_ok:
        return C.oracle_result(False, 0, math.inf, TOLERANCE, "coverage", {"windows": len(windows)})
    w = windows[0]
    err, row_bad = 0.0, 0
    for i, r in by_index.items():                                  # every node row: grouping sums + population flag
        terms = [r[t] for t in TERMS]
        expect_pop = degree[i] >= 2 and _valid(terms)
        if bool(r["in_population"]) != expect_pop:
            row_bad += 1
        if expect_pop:
            err = max(err, _close(r["D_dyadic"], math.fsum(terms[:3])), _close(r["S_structural"], math.fsum(terms[3:])),
                      _close(r["C_total"], math.fsum(terms)))
    ind = _independent_window(by_index, degree)
    for key in ("var_D", "var_S", "two_cov_DS", "var_total_direct"):
        err = max(err, _close(w[key], ind[key]))
    counts_ok = (w["n_analysed"] == ind["n_analysed"] and w["n_all_egos"] == len(degree)
                 and w["n_degree_ge2"] == sum(1 for k in degree if k >= 2)
                 and w["n_isolates"] == list(degree).count(0) and w["n_degree1"] == list(degree).count(1))
    zero_ok = (w["shares_null_reason"] is not None) == (w["var_total_direct"] in (None, 0.0))
    identity_ok = w["identity_ok"] in (True, None)
    # independent sparse JS7 terms on selected egos + exact native parity (same reference as JS_seven_binary_O1)
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    A = K.csr(graph)
    burt = L.SparseBurt(graph["adjacency"])
    term_err, identity_err = 0.0, 0.0
    for i in egos:
        ref = K.reference_ego(A, degree, i, {"js"})
        term_err = max(term_err, max(C.abs_err(by_index[i][t], e) for t, e in zip(TERMS, ref["js"])))
        if by_index[i]["in_population"]:                      # JS7 algebraic identity: T1+..+T7 = Burt constraint
            identity_err = max(identity_err, C.abs_err(by_index[i]["C_total"], burt.ego(i)["total"]))
    term_err = max(term_err, identity_err)
    parity = K.native_score_parity(graph, by_index, egos + isolates[:3],
                                   lambda s: {t: s[f"js{n}"] for n, t in enumerate(TERMS, start=1)},
                                   lambda r: {t: r[t] for t in TERMS}, sample_seed)
    accepted = accepted_js7_parity(graph, by_index)
    terms_ok = accepted.get("accepted_js7_mismatches", 0) == 0 and term_err <= K.TOL_ABS and parity["native_parity_exact_mismatches"] == 0 and (
        parity["native_parity_checked"] > 0 or not degree)
    ok = row_bad == 0 and counts_ok and zero_ok and identity_ok and terms_ok and err <= TOLERANCE
    return C.oracle_result(ok, len(rows), err if terms_ok else math.inf, TOLERANCE,
                           "every node row (population flag, D/S/C group sums) + window moments vs an independent "
                           "np.cov(ddof=0) 7x7 block sum + count recheck; JS7 terms vs the sparse Eq. (5) reference "
                           "on selected egos and exact metrics_v2.score parity", {
                               "layer": L.graph_layer(graph), "selection": selection, "term_reference_checked": len(egos),
                               "term_max_abs_error": term_err, "js7_burt_identity_max_abs_error": identity_err, "population_flag_failures": row_bad,
                               "counts_ok": counts_ok, "zero_variance_rule_ok": zero_ok, "identity_ok": identity_ok,
                               "independent": ind, **accepted, **parity})


def estimate_work(graph: dict) -> dict:
    est = E.estimate_one_mode(graph, "JS_seven_binary_O1")
    n = len(graph["degree"])
    extra_bytes = 900 * n                                            # node rows twice (rows + numpy copies)
    return {**est, "est_seconds": float(round(est["est_seconds"] * 1.1 + 2e-5 * n, 3)),
            "est_peak_rss_bytes": int(est["est_peak_rss_bytes"] + extra_bytes),
            "est_output_bytes": int(est.get("est_output_bytes", 0) + 120 * n)}
