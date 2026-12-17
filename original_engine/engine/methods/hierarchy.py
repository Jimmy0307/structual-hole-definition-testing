"""Plugin (V3.2 CANDIDATE, staged in p4_staging_v3_2/hierarchy; P4 lane sources9): hierarchy - Burt's Coleman-Theil concentration of constraint.

    H_i = [sum_{j in N(i)} r_ij ln r_ij] / [N ln N],  r_ij = c_ij / (C_i / N),  C_i = sum_j c_ij,  N = |N(i)|
        = sum_j (c_ij / C_i) ln(N c_ij / C_i) / ln N                     (identical algebra; native metrics_v2 form)
    c_ij = (p_ij + sum_{q in N(i) & N(j)} p_iq p_qj)^2, p_ij = 1/k_i on the binary undirected projection.

FORMULA ANCHOR - researcher decision R5-A4 (RESEARCHER_DECISIONS_P4.md round 5, 2026-12-09): Burt 2015 p.152 is the
verifiable formula anchor; 1992 pp.70-71 marked UNVERIFIED_LOCAL; degree<=1 -> null; no arbitrary clamping of
legitimate floating-point error; after the oracle passes, release the tasks that fit the resource gate.
  * PRIMARY named by the researcher: Burt (1992) Structural Holes, pp. 70-71, Eq. 2.8-2.9 -> UNVERIFIED_LOCAL.  The
    only local "Burt (1992)" file (sha256 2d262a8f...) is the 34-page condensed anthology chapter "The Social Structure
    of Competition" (Nohria & Eccles eds., Networks and Organizations, pp. 57-91); full local Tesseract 5.5 OCR of all
    34 pages finds no hierarchy formula, no Eq. 2.8/2.9 (its own pp. 70-71 are Figures 2-4/2-5 on efficiency).
  * AUTHOR RESTATEMENT (verified local primary PDF, sha256 df794ea8...): Burt (2015) Social Networks 43:149-161,
    PDF p. 4 (journal p. 152): "Network Hierarchy = [sum_k r_ek (ln r_ek)]/[N_e (ln N_e)] ... r_ek = c_ek/(C/N_e)"
    explicitly citing "(Burt, 1992, pp. 70-71)"; Fig. 1 (PDF p. 3) gives worked values (hierarchy x 100: partner
    networks 7 / 25 / 50, broker and clique networks 0) that this plugin reproduces (tests).
  * SECONDARY: Lin et al. (2022) IEEE TCSS 9(3) review, PDF p. 4 Eq. (3) (sha256 e510a5c6...); native
    revision_20261203/metrics_v2.py:44 (sha256 a427f96c...) implements the same expression.
Boundary conventions (not stated by any local source; they follow from the formula and the native):
  N = 0 (isolate): c_ij, C and H undefined -> null, ISOLATE_UNDEFINED.
  N = 1: r = 1, numerator 1*ln 1 = 0, denominator 1*ln 1 = 0 -> 0/0 -> null, DEGREE_ONE_UNDEFINED_ZERO_OVER_ZERO.
  C = 0 cannot occur for N >= 1 on a binary graph (c_ij >= p_ij^2 = 1/N^2 > 0); kept as a guarded null
  (CONSTRAINT_ZERO_UNDEFINED) exactly as the native's "if k>1 and C" test.  No 0*ln 0 convention is needed (r > 0).
  A star (alters pairwise unconnected) or a vertex-transitive ego network gives H = 0 up to float rounding; the value
  is NOT clamped (native semantics: tiny negative/positive rounding residue is kept).

Native binding: EXACT PORT of the metrics_v2.score statements that produce `local` / `C` / `hierarchy` (same set-graph
operands, same iteration and accumulation order); the oracle re-runs metrics_v2.score itself on a seeded subset and
requires bit equality.  compute does not call score() because score() also runs the O(k^2) PQ / JS7 loops.
Layers: CPC_subclass_projection, CPC_group_projection (binary sidecars) and assignee_projection (P0 binary core).
Eligibility: anchor accepted (R5-A4).  Cells become eligible only after the orchestrator copies this file byte-identical
to S/methods/hierarchy.py and merges the V3.2 addendum rows; the supervisor resource preflight (estimate_work) then
blocks the cells that do not fit the 1800 s wall / 4 GiB default / 12 GiB CPC_group tier gate.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_S = Path(r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203"
          r"\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208")
_HERE = Path(__file__).resolve().parent
_METHODS = str(_HERE if (_HERE / "_p4_c1b_common.py").is_file() else _S / "methods")
if _METHODS not in sys.path:
    sys.path.append(_METHODS)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_c1b_common as K  # noqa: E402

METHOD_ID = "hierarchy"
PLUGIN_VERSION = "1.0.0-v3_2"
UNIT_LEVEL = "node"
NATIVES = ("metrics_v2",)
NETWORK_LAYERS = ("CPC_subclass_projection", "CPC_group_projection", "assignee_projection")
DOMAIN = L.domain_block({"directed": False, "weighted": False, "requires": []}, NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "BURT_2015_P152_COLEMAN_THEIL_HIERARCHY",
    "formula_anchor": "Burt2015_SocNet43_p152_pdf_p4_sha256_df794ea8ae5fa67d04ebc76b3ae7f2ecdcda85b8b4bf5c56a649d63f9344b2b0",
    "burt1992_pp70_71_eq2_8_2_9": "UNVERIFIED_LOCAL",
    "decision_ref": "RESEARCHER_DECISIONS_P4.md R5-A4",
    "constraint_input": "burt_dyadic_constraint_binary_p_ij_eq_1_over_k",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
    "isolate_semantics": "undefined_null",
    "degree_one_semantics": "undefined_null_zero_over_zero",
    "rounding_residue": "not_clamped_native_semantics",
}
ANCHOR = {
    "primary_named_by_researcher": "Burt (1992) Structural Holes pp. 70-71 Eq. 2.8-2.9: UNVERIFIED_LOCAL",
    "author_restatement_used": "Burt (2015) Social Networks 43:149-161, PDF p. 4 (journal p. 152) + Fig. 1 PDF p. 3",
    "author_restatement_pdf_sha256": "df794ea8ae5fa67d04ebc76b3ae7f2ecdcda85b8b4bf5c56a649d63f9344b2b0",
    "secondary": "Lin et al. (2022) IEEE TCSS 9(3) PDF p. 4 Eq. (3), sha256 e510a5c6888aa0969897007ef29feec39ecf321a87928e95fb832b5be43f9ef1",
    "local_burt1992_scan_sha256": "2d262a8fcf11e849665c193c0f5a50a39bce6bef2af0559bbd1d39f58297251d",
    "local_burt1992_scan_identity": "condensed anthology chapter (Networks and Organizations pp. 57-91); OCR: no hierarchy formula",
    "anchor_decision": "R5-A4: Burt 2015 p.152 = verifiable formula anchor; Burt 1992 pp.70-71 = UNVERIFIED_LOCAL; "
                       "degree<=1 -> null; legitimate float residue not clamped",
    "decision_file_sha256_at_staging": "4c9336a67bba1b3eca1d32af3411792060f9e2d4afc755ced09914d4e0638595",
    "validation_status": "ORACLE_PASS_ANCHOR_BURT2015_P152_R5_A4; BURT1992_PP70_71_UNVERIFIED_LOCAL",
}
SOURCE = {
    "registry_row_method_id": METHOD_ID,
    "registry_path": str(C.REGISTRY_PATH),
    "registry_sha256": C.REGISTRY_SHA256,
    "registry_gate_original": "BASELINE_STATUS_CARRIED_OR_EXCEPTION (unchanged)",
    "formula_source_ids": "Burt15_p152_hierarchy (anchor, R5-A4); Burt92_pp70_71 UNVERIFIED_LOCAL",
    "decision_ref": "RESEARCHER_DECISIONS_P4.md R5-A4",
    "formula_locators": "Burt 2015 PDF p.4 (journal p.152) 'Network Hierarchy = ...'; Fig. 1 PDF p.3; Lin 2022 PDF p.4 Eq.(3)",
    "anchor": ANCHOR,
    "native_function": "metrics_v2.score(g, i)['hierarchy']",
    "native_binding": "EXACT_PORT:hierarchy.port_hierarchy",
    "native_code_paths": [str(K.NATIVE[n][0]) for n in NATIVES],
    "native_code_sha256": {str(K.NATIVE[n][0]): K.NATIVE[n][1] for n in NATIVES},
    "notes": "V3.2 candidate staged in p4_staging_v3_2/hierarchy; anchor accepted by R5-A4; installed only by the "
             "orchestrator at the switch point.",
}
OUTPUT_COLUMNS = ["node_id", "degree", "hierarchy", "constraint_C", "undefined_reason"]
TOLERANCE = 1e-10          # stated in advance: abs error vs the independent sparse / NetworkX references
NATIVE_TOLERANCE = 0.0     # bit equality vs metrics_v2.score on the seeded parity subset


def domain_check(graph: dict) -> list[str]:
    failures = L.layer_failures(graph, DOMAIN)
    if failures:
        return failures
    return C.binary_graph_failures(graph, ()) + K.native_failures(NATIVES)


def port_hierarchy(g, i) -> tuple[float | None, float | None, str | None]:
    """metrics_v2.score: alters = g[i]; k = len(alters); for j in alters: mids = g[j] & alters;
    x = [1./(k*len(g[q])) for q in mids]; indirect = sum(x); cj = (1./k + indirect)**2; C += cj; local.append(cj);
    hierarchy = (sum((v/C)*log(k*v/C) for v in local)/log(k)) if k>1 and C else None  (k = 0 -> base None)."""
    alters = g[i]
    k = len(alters)
    if not k:
        return None, None, "ISOLATE_UNDEFINED"
    Ct = 0.
    local = []
    for j in alters:
        mids = g[j] & alters
        x = [1. / (k * len(g[q])) for q in mids]
        indirect = sum(x)
        cj = (1. / k + indirect) ** 2
        Ct += cj
        local.append(cj)
    if k <= 1:
        return None, Ct, "DEGREE_ONE_UNDEFINED_ZERO_OVER_ZERO"
    if not Ct:
        return None, Ct, "CONSTRAINT_ZERO_UNDEFINED"
    return sum((v / Ct) * math.log(k * v / Ct) for v in local) / math.log(k), Ct, None


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    K.load_native("metrics_v2")  # hash gate on every call path
    g = K.set_graph(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        h, c_total, reason = port_hierarchy(g, i)
        rows.append({"node_id": ids[i], "degree": degree[i], "hierarchy": h, "constraint_C": c_total,
                     "undefined_reason": reason})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def burt2015_hierarchy(dyadic) -> float | None:
    """Independent evaluation in the Burt (2015) r-form: r = c/(C/N); H = sum r ln r / (N ln N)."""
    values = [float(v) for v in dyadic]
    n = len(values)
    if n <= 1:
        return None
    total = math.fsum(values)
    if total <= 0:
        return None
    mean = total / n
    return math.fsum((v / mean) * math.log(v / mean) for v in values) / (n * math.log(n))


def _reason_for(k: int) -> str | None:
    return "ISOLATE_UNDEFINED" if k == 0 else ("DEGREE_ONE_UNDEFINED_ZERO_OVER_ZERO" if k == 1 else None)


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import networkx as nx

    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)

    def sparse_expect(ref, i):
        ego = ref.ego(i)
        return {"hierarchy": burt2015_hierarchy(ego["dyadic"]), "constraint_C": math.fsum(map(float, ego["dyadic"]))}

    def nx_expect(G, i):
        dyadic = [nx.local_constraint(G, i, j) for j in sorted(G[i])]
        return {"hierarchy": burt2015_hierarchy(dyadic), "constraint_C": math.fsum(dyadic)}

    result = L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE,
        isolate_ok=lambda r: r["hierarchy"] is None and r["constraint_C"] is None and r["undefined_reason"] == "ISOLATE_UNDEFINED",
        row_check=lambda r, i: r["degree"] == degree[i] and r["undefined_reason"] == _reason_for(degree[i])
        and ((r["hierarchy"] is None) == (degree[i] <= 1)),
        sparse_expect=sparse_expect, nx_expect=nx_expect,
        observed=lambda r: {"hierarchy": r["hierarchy"], "constraint_C": r["constraint_C"]},
        method="scipy sparse P=D^-1 A, c_ij=(P_ij+(P[i]@P)_j)^2, Burt-2015 r-form H on every selected ego + "
               "nx.local_constraint r-form H on a bounded two-hop graph + bit-exact metrics_v2.score parity subset")
    by_index_full = C.index_rows(graph, rows, "node_id")
    egos, isolates, _ = C.select_oracle_egos(graph, list(by_index_full), sample_seed)
    parity = K.native_score_parity(graph, by_index_full, egos + isolates[:3],
                                   extract=lambda s: {"hierarchy": s["hierarchy"]},
                                   observed=lambda r: {"hierarchy": r["hierarchy"]}, seed=sample_seed)
    ok = (result["status"] == "PASS" and coverage_ok and parity["native_parity_exact_mismatches"] == 0
          and parity["native_parity_checked"] > 0)
    details = {**result["details"], **parity, "row_coverage_and_degree_ok": bool(coverage_ok),
               "native_tolerance": NATIVE_TOLERANCE, "anchor": ANCHOR["validation_status"]}
    return {**result, "status": "PASS" if ok else "FAIL", "details": details}


# Kernel rate per unit of F_min = sum_i sum_{j in N(i)} min(k_i, k_j) (upper bound of the set-intersection work),
# calibrated on REAL accepted runs: constraint_binary@CPC_group_projection compute_seconds / F_min = 2.01e-7 (year_2017,
# 966.7 s) and 1.95e-7 (year_2023, 1098.8 s).  Stratified per-ego sampling (p4_impl/sources9/pilot/GROUPSAMPLE_*.json)
# puts the hierarchy kernel at 0.75-0.80 x the constraint_binary kernel on the same egos (absolute sampler rates
# 1.57e-7 / 2.84e-7 differ with machine load; the ratio is stable).  Estimate = constraint_binary rate x 1.25 margin.
SEC_PER_FMIN = 2.01e-7 * 1.25
FMIN_OVER_SUMK2_FALLBACK = 0.5    # degree-only graphs (no adjacency): observed F_min / sum k^2 = 0.43-0.46 on CPC_group


def _f_min(graph: dict) -> int:
    import numpy as np

    adjacency = graph.get("adjacency")
    k = np.asarray(graph["degree"], dtype=np.int64)
    if adjacency is None:
        return int(FMIN_OVER_SUMK2_FALLBACK * int((k * k).sum()))
    indptr, flat = L.adjacency_csr(adjacency)
    ego = np.repeat(np.arange(k.size, dtype=np.int64), np.diff(indptr))
    return int(np.minimum(k[ego], k[flat]).sum())


def estimate_work(graph: dict) -> dict:
    """Whole-cell estimate: max(constraint-equivalent sum k^2 model, measured F_min kernel rate) + set graph + log per
    alter + oracle (sparse Burt reference, NetworkX budget) + the 30 s native-parity cap."""
    est = dict(L.estimate(graph, compute="burt", rows=len(graph["degree"]), oracle="burt"))
    m = int(graph.get("edge_count", sum(graph["degree"]) // 2))
    f_min = _f_min(graph)
    sumk2_compute = est["model"]["sum_k2"] * L.SEC_PER_ALTER_DEGREE
    kernel = SEC_PER_FMIN * f_min
    extra_kernel = max(0.0, kernel - sumk2_compute)
    est["est_seconds"] = float(round(est["est_seconds"] + extra_kernel + 2 * m * (4.0e-7 + 1.5e-7)
                                     + K.NATIVE_PARITY_SECONDS, 3))
    est["est_peak_rss_bytes"] = int(est["est_peak_rss_bytes"] + 70 * 2 * m)  # set graph (cached) ~70 B per arc
    est["work_units"] = int(est["work_units"] + f_min)
    est["model"] = {**est["model"], "F_min": f_min, "kernel_seconds_fmin_model": round(kernel, 3),
                    "kernel_seconds_sumk2_model": round(sumk2_compute, 3),
                    "hierarchy_surcharge": "max(F_min x 2.51e-7 s, sum k^2 model); set_graph 4e-7 s + 70 B per arc; "
                                           "log 1.5e-7 s per arc; native parity cap 30 s"}
    return est
