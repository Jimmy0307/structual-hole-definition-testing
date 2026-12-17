"""P4 Lane C1b resource preflight for the seven C1b plugins (NOT a plugin; no METHOD_ID).

estimate_work must be honest: est_seconds and est_peak_rss_bytes cover the WHOLE cell process the harness runs
(graph load + domain_check + compute + row handling/merge + oracle), because the harness caps (4 GiB RSS, 1,800 s wall;
12 GiB single-worker tier for CPC_group_projection RSS only) apply to that process.  Nothing here changes a formula;
a cell whose estimate exceeds a cap is meant to be BLOCKED by the harness.

Work features are exact functions of the loaded graph (numpy, no sampling):
  one-mode   F_min     = sum_i sum_{j in N(i)} min(k_i, k_j)          set intersections g[j] & alters (P, Q, JS7)
             F_pairmin = sum_i sum_{a<b in N(i)} min(k_a, k_b)         PQ loop over alter pairs (upper bound: adjacent
                                                                       pairs are skipped by the native)
             F_pairs   = sum_i C(k_i, 2)                               PQ loop iterations
             F_js      = sum_i sum_{j in N(i)} min(k_i, k_j)^2          JS7 quadruple loop (upper bound)
  two-mode   see _p4_c1b_common.estimate_two_mode_features.
Coefficients were calibrated on measured runs (p4_lane_c/methods_build/measurements/*.json): CPC_subclass_projection
year_2017 (full cells), CPC_group_projection year_2017 (stratified per-ego timings + graph-representation memory on an
edge subset, extrapolated; the full graph does not fit the RAM available on the build machine), and
assignee_patent_incidence year_2017 (full cells).  Constants carry a safety factor SAFETY (>= 1).
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p4_c1b_common as K  # noqa: E402

SAFETY = 1.5          # wall-time safety factor (covers per-ego rate maximum over the pooled fit)
SAFETY_RSS = 1.25     # RSS safety factor on a phase-max model built from measured CPC_group year_2017 figures
MIB = 1024 * 1024

# ----------------------------------------------------------------- one-mode calibration (seconds per unit, bytes)
# Measured compute rates (Python 3.14, build machine): P 6.2e-8 s/F_min (CPC_subclass full) and 7.2e-8 pooled / 1.2e-7 max
# (CPC_group 34 stratified egos, k up to 8,902); PQ 3.3-4.8e-8 s/F_pairmin (subclass) and 4.6e-8 pooled / 6.4e-8 max (group);
# JS7 1.2e-7 s/F_js (subclass) and 9.5e-8 pooled / 1.45e-7 max (group).  Coefficients sit at the pooled/subclass level and
# SAFETY covers the per-ego maximum.  Memory (CPC_group year_2017 full harness load, 9,190,948 edges): resident graph
# ~170 B/edge after load, load transient peak ~267 B/edge, set graph ~60 B/arc, estimate_work numpy features ~39 B/arc;
# the coefficients below round these up.  Peak RSS = SAFETY_RSS * max(load transient, steady state); measured full P cell on CPC_group 2017 (bare process): 2.68 GB peak, 360 s.
ONE_MODE = {
    # graph load through shb_graph_sidecar (adjacency tuples + edge_pairs) and the harness copy
    "load_sec_per_edge": 1.5e-6, "load_sec_per_node": 4.0e-6,   # measured 4.2 s / 9.19M edges (CPC_group 2017)
    "graph_bytes_per_edge": 185, "graph_bytes_per_node": 400, "load_transient_bytes_per_edge": 290,
    # C.binary_graph_failures python walk + set_graph build
    "domain_sec_per_arc": 8.0e-7, "setgraph_sec_per_arc": 4.0e-7, "setgraph_bytes_per_arc": 70, "features_bytes_per_arc": 45,
    # compute
    "P_sec_per_min": 8.0e-8, "P_sec_per_arc": 1.5e-7,
    "PQ_sec_per_pair": 2.5e-7, "PQ_sec_per_pairmin": 5.0e-8,
    "JS_sec_per_js": 1.2e-7, "JS_sec_per_min": 8.0e-8, "JS_sec_per_arc": 6.0e-7,
    # per output row (validate, canonical JSON, merge read-back, parquet)
    "sec_per_row": 1.2e-5, "bytes_per_row": 1500,
    # oracle (selected egos): sub-matrix extraction ~ sum_{q in N(i)} k_q, common-neighbour products, Burt reference
    "oracle_sec_per_selected_alter_degree": 2.0e-8, "oracle_sec_per_selected_ego": 1.5e-3,
    "oracle_pq_sec_per_selected_pairmin": 1.0e-8, "oracle_js_sec_per_selected_js": 2.0e-8,
    "oracle_bytes_per_arc": 40, "oracle_fixed_bytes": 3 * K.BLOCK_CELLS * 8,
    "parity_seconds_cap": K.NATIVE_PARITY_SECONDS,
    "base_bytes": 320 * MIB, "base_seconds": 3.0,
}

# ----------------------------------------------------------------- two-mode calibration
TWO_MODE = {
    "load_sec_per_incidence": 4.0e-6, "load_sec_per_node": 4.0e-6,
    "graph_bytes_per_incidence": 260, "graph_bytes_per_node": 450,
    "domain_sec_per_incidence": 2.0e-7,
    "maps_sec_per_incidence": 6.0e-7, "maps_bytes_per_incidence": 250,
    "native_sec_per_member_visit": 1.5e-6, "native_sec_per_team_pair": 4.0e-7, "native_sec_per_node": 3.0e-6,
    "dyadic_sec_per_alter_read": 5.0e-8, "dyadic_sec_per_dyad": 2.0e-6,
    "sec_per_row": 1.2e-5, "bytes_per_row": 1500,
    "oracle_sec_per_selected_ego": 1.5e-3, "oracle_sec_per_incidence": 2.0e-6, "oracle_bytes_per_incidence": 120,
    "parity_seconds_cap": K.NATIVE_PARITY_SECONDS,
    "base_bytes": 360 * MIB, "base_seconds": 4.0,
}


def one_mode_features(graph: dict) -> dict:
    """Exact work features from the adjacency (numpy; O(m) memory int32 / int64)."""
    import numpy as np

    import _layer_sidecar_p3 as L

    indptr, flat = L.adjacency_csr(graph["adjacency"])
    k = np.diff(indptr).astype(np.int64)
    n = int(k.size)
    ego = np.repeat(np.arange(n, dtype=np.int64), k)
    mins = np.minimum(k[ego], k[flat])
    f_min = int(mins.sum())
    f_js = int((mins * mins).sum())
    del ego, mins
    alter_deg = k[flat].astype(np.int64)
    f_pairmin = 0
    sel_alter_degree = 0
    for i in np.flatnonzero(k >= 2).tolist():
        d = np.sort(alter_deg[indptr[i]:indptr[i + 1]])
        r = np.arange(d.size - 1, -1, -1, dtype=np.int64)          # number of later (larger-or-equal) alters
        f_pairmin += int((d * r).sum())
    egos, _, _ = C.select_oracle_egos(graph, range(n), 20261208)
    sel_alter_degree = int(sum(int(alter_deg[indptr[i]:indptr[i + 1]].sum()) for i in egos))
    sel_pairmin = 0
    sel_js = 0
    for i in egos:
        d = np.sort(alter_deg[indptr[i]:indptr[i + 1]])
        r = np.arange(d.size - 1, -1, -1, dtype=np.int64)
        sel_pairmin += int((d * r).sum())
        m_i = np.minimum(d, k[i])
        sel_js += int((m_i * m_i).sum())
    return {"n": n, "m": int(flat.size // 2), "arcs": int(flat.size), "max_degree": int(k.max(initial=0)),
            "isolates": int((k == 0).sum()), "F_min": f_min, "F_pairs": int((k * (k - 1) // 2).sum()),
            "F_pairmin": f_pairmin, "F_js": f_js, "selected_egos": len(egos),
            "selected_alter_degree": sel_alter_degree, "selected_pairmin": sel_pairmin, "selected_js": sel_js}


def _one_mode_compute_seconds(method: str, f: dict) -> float:
    c = ONE_MODE
    if method == "P":
        return c["P_sec_per_min"] * f["F_min"] + c["P_sec_per_arc"] * f["arcs"]
    if method == "PQ":
        return c["PQ_sec_per_pair"] * f["F_pairs"] + c["PQ_sec_per_pairmin"] * f["F_pairmin"]
    if method == "Q":  # port_Q = P statements + PQ loop
        return _one_mode_compute_seconds("P", f) + _one_mode_compute_seconds("PQ", f)
    if method == "JS_seven_binary_O1":
        return c["JS_sec_per_js"] * f["F_js"] + c["JS_sec_per_min"] * f["F_min"] + c["JS_sec_per_arc"] * f["arcs"]
    raise ValueError(method)


def _one_mode_oracle_seconds(method: str, f: dict) -> float:
    c = ONE_MODE
    sec = c["oracle_sec_per_selected_alter_degree"] * f["selected_alter_degree"] + c["oracle_sec_per_selected_ego"] * f["selected_egos"]
    if method in ("PQ", "Q"):
        sec += c["oracle_pq_sec_per_selected_pairmin"] * f["selected_pairmin"]
    if method == "JS_seven_binary_O1":
        sec += c["oracle_js_sec_per_selected_js"] * f["selected_js"] + 4.0e-7 * f["arcs"]  # SparseBurt build
    return sec + c["parity_seconds_cap"]


def estimate_one_mode(graph: dict, method: str) -> dict:
    c = ONE_MODE
    f = one_mode_features(graph)
    n, m, arcs = f["n"], f["m"], f["arcs"]
    parts = {
        "graph_load": c["load_sec_per_edge"] * m + c["load_sec_per_node"] * n,
        "domain_check": c["domain_sec_per_arc"] * arcs,
        "set_graph": c["setgraph_sec_per_arc"] * arcs,
        "compute": _one_mode_compute_seconds(method, f),
        "rows": c["sec_per_row"] * n,
        "oracle": _one_mode_oracle_seconds(method, f),
        "fixed": c["base_seconds"],
    }
    seconds = SAFETY * sum(parts.values())
    rss_parts = {
        "base": c["base_bytes"],
        "graph": c["graph_bytes_per_edge"] * m + c["graph_bytes_per_node"] * n,
        "set_graph": c["setgraph_bytes_per_arc"] * arcs,
        "features": c["features_bytes_per_arc"] * arcs,
        "rows": c["bytes_per_row"] * n,
        "oracle": c["oracle_bytes_per_arc"] * arcs + c["oracle_fixed_bytes"]
        + (24 * arcs if method == "JS_seven_binary_O1" else 0),
    }
    load_peak = c["base_bytes"] + c["load_transient_bytes_per_edge"] * m + c["graph_bytes_per_node"] * n
    rss_parts["load_transient_peak_(max_not_sum)"] = load_peak
    # phases are sequential: the set graph (cached) lives through compute/rows; numpy features (estimate_work) and the
    # oracle matrices are built and freed around it (measured CPC_group 2017 P cell: 2.68 GB process peak, in compute)
    steady = rss_parts["base"] + rss_parts["graph"] + max(rss_parts["set_graph"] + rss_parts["rows"],
                                                          rss_parts["features"], rss_parts["oracle"])  # oracle phase peak measured 2.20 GB < compute 2.68 GB
    rss = int(SAFETY_RSS * max(load_peak, steady))
    work = f["F_min"] + (f["F_pairmin"] + f["F_pairs"] if method in ("PQ", "Q") else 0) + (f["F_js"] if method == "JS_seven_binary_O1" else 0)
    return {"work_units": int(work + arcs), "est_seconds": float(round(seconds, 3)), "est_peak_rss_bytes": rss,
            "est_output_bytes": int(n * 300),
            "model": {"method": method, "features": f, "seconds_parts": {k: round(v, 3) for k, v in parts.items()},
                      "rss_parts": {k: int(v) for k, v in rss_parts.items()}, "safety": SAFETY,
                      "safety_rss": SAFETY_RSS, "calibration": "p4_lane_c/methods_build/measurements (year_2017 runs)"}}


def estimate_two_mode(graph: dict, method: str) -> dict:
    c = TWO_MODE
    f = K.estimate_two_mode_features(graph)
    n, inc = f["n"], f["incidences"]
    if method == "BC_constraint_dyadic":
        compute = c["dyadic_sec_per_alter_read"] * f["alter_reads_upper"] + c["dyadic_sec_per_dyad"] * f["dyads_upper"] \
            + c["native_sec_per_member_visit"] * f["member_visits"] + c["native_sec_per_node"] * n
        rows = f["dyads_upper"]
        oracle = c["oracle_sec_per_incidence"] * inc + 3.0e-6 * rows
    else:
        compute = c["native_sec_per_member_visit"] * f["member_visits"] + c["native_sec_per_team_pair"] * f["team_pairs"] \
            + c["native_sec_per_node"] * n
        rows = n
        egos = min(n, C.ORACLE_FULL_LIMIT if n <= C.ORACLE_FULL_LIMIT else C.ORACLE_SAMPLE_SIZE + C.ORACLE_TOP_DEGREE)
        oracle = c["oracle_sec_per_selected_ego"] * egos + c["oracle_sec_per_incidence"] * inc + c["parity_seconds_cap"]
    parts = {
        "graph_load": c["load_sec_per_incidence"] * inc + c["load_sec_per_node"] * n,
        "domain_check": c["domain_sec_per_incidence"] * inc,
        "incidence_maps": c["maps_sec_per_incidence"] * inc,
        "compute": compute, "rows": c["sec_per_row"] * rows, "oracle": oracle, "fixed": c["base_seconds"],
    }
    rss_parts = {
        "base": c["base_bytes"],
        "graph": c["graph_bytes_per_incidence"] * inc + c["graph_bytes_per_node"] * n,
        "incidence_maps": c["maps_bytes_per_incidence"] * inc,
        "rows": c["bytes_per_row"] * rows,
        "oracle": c["oracle_bytes_per_incidence"] * inc + (60 * f["dyads_upper"] if method == "BC_constraint_dyadic" else 0),
    }
    return {"work_units": int(f["member_visits"] + f["team_pairs"] + (f["alter_reads_upper"] if method == "BC_constraint_dyadic" else 0)),
            "est_seconds": float(round(SAFETY * sum(parts.values()), 3)),
            "est_peak_rss_bytes": int(SAFETY_RSS * sum(rss_parts.values())),
            "est_output_bytes": int(rows * 300),
            "model": {"method": method, "features": f, "seconds_parts": {k: round(v, 3) for k, v in parts.items()},
                      "rss_parts": {k: int(v) for k, v in rss_parts.items()}, "safety": SAFETY,
                      "safety_rss": SAFETY_RSS, "calibration": "p4_lane_c/methods_build/measurements (year_2017 runs)"}}
