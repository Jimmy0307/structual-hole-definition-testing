"""P4 community lane resource preflight (NOT a plugin; no METHOD_ID).

estimate_work must cover the WHOLE cell process the harness runs (graph load + domain_check + compute + rows/merge +
oracle) because the harness caps (default RSS cap, 1,800 s wall; CPC_group 12 GiB tier for RSS only) apply to it.
Nothing here changes a formula; a cell whose estimate exceeds a cap is meant to be BLOCKED by the supervisor preflight.

Cost drivers (exact functions of the loaded graph, computed with scipy in O(m)):
  * networkx graph build + Louvain (run twice: compute and the oracle's reproduction): seconds and bytes per arc/node;
  * HIS: per connected component, iterations x (arcs_K x l_K + n_K x l_K x log2 l_K) with a CONSERVATIVE PROXY for
    the community count l_K (unknown before Louvain): l_K ~ min(n_K, ceil(min(sqrt(2 m_K), 2 sqrt(n_K))) + 2)
    (resolution-limit scale sqrt(2m), Fortunato & Barthelemy 2007, capped by 2 sqrt(n)); observed l_K on the pilots:
    26 vs proxy 113 (assignee 2016 LCC), 90 vs 281 (assignee pooled LCC), 5 vs 54 (CPC_subclass).  It is an
    empirical proxy, not a theorem: a cell exceeding it is still stopped by the harness wall cap.  The oracle's
    independent kernel / literal enumeration is charged at ORACLE_HIS_FACTOR times the native cost;
  * MaxD: one native evaluator call per node, each O(m) (cross-edge recomputation inside the native).
Coefficients are calibrated on the measured pilot runs in p4_impl/community/evidence/pilot_*.json (Python 3.14,
networkx 3.6.1) and carry safety factors (SAFETY, SAFETY_RSS >= 1).
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _layer_sidecar_p3 as L  # noqa: E402

SAFETY = 2.0
SAFETY_RSS = 1.3
MIB = 1024 * 1024
L_FACTOR = 1.0               # multiplies the l_K proxy
HIS_ITERATIONS = 60          # observed max 37 on the assignee pilot; bound
ORACLE_HIS_FACTOR = 3.0      # observed oracle/native HIS ratio ~2 (assignee pooled pilot)

COEF = {
    # harness graph load (same constants as the P4 C1b one-mode model)
    "load_sec_per_edge": 1.5e-6, "load_sec_per_node": 4.0e-6,
    "graph_bytes_per_edge": 185, "graph_bytes_per_node": 400, "load_transient_bytes_per_edge": 290,
    "domain_sec_per_arc": 8.0e-7,
    # networkx graph + Louvain (per run; the oracle runs it a second time)
    "nx_build_sec_per_arc": 1.0e-6, "nx_build_sec_per_node": 2.0e-6,
    "louvain_sec_per_arc": 1.3e-5,   # synthetic G(n=3000, m=300k) worst case (no community structure); real pilots 4.6e-6
    "louvain_sec_per_node": 2.5e-4,   # pilots: 31.6-52.6 s / 216k nodes (machine load)
    "nx_bytes_per_arc": 260,   # synthetic: nx graph 119 B/arc + Louvain peak 202 B/arc -> 2 x 260 covers both
    "nx_bytes_per_node": 700,
    # HIS native kernel
    "his_sec_per_arc_comm": 2.0e-8, "his_sec_per_cell_log": 3.0e-8, "his_bytes_per_cell": 160,  # ~20 float64 n x l arrays
    # MaxD native evaluator call per node
    "maxd_sec_per_call_edge": 1.2e-8, "maxd_sec_per_call": 4.0e-4,  # fit: 4.2e-4 s @7.1k, 8.8e-4 s @52k edges
    # rows / merge / parquet
    "sec_per_row": 2.5e-5, "bytes_per_row": 2000,
    "base_bytes": 350 * MIB, "base_seconds": 4.0,
}


def features(graph: dict) -> dict:
    import numpy as np
    from scipy import sparse
    from scipy.sparse.csgraph import connected_components

    indptr, flat = L.adjacency_csr(graph["adjacency"])
    n = len(graph["adjacency"])
    arcs = int(flat.size)
    if n == 0:
        return {"n": 0, "m": 0, "arcs": 0, "components": 0, "his_cells": 0, "his_arc_comm": 0, "his_cell_log": 0.0,
                "max_component": 0, "l_bound_max": 0}
    A = sparse.csr_matrix((np.ones(arcs, dtype=np.int8), flat, indptr), shape=(n, n))
    ncomp, comp = connected_components(A, directed=False)
    sizes = np.bincount(comp, minlength=ncomp).astype(np.float64)
    arcs_k = np.bincount(comp, weights=np.diff(indptr).astype(np.float64), minlength=ncomp)
    m_k = arcs_k / 2.0
    l_bound = np.minimum(sizes, np.ceil(L_FACTOR * np.minimum(np.sqrt(2.0 * m_k), 2.0 * np.sqrt(sizes))) + 2.0)
    l_bound[sizes < 3] = 1.0            # a component of <= 2 nodes holds at most one Louvain community (tested)
    multi = l_bound >= 2
    cells = sizes[multi] * l_bound[multi]
    return {"n": n, "m": arcs // 2, "arcs": arcs, "components": int(ncomp), "max_component": int(sizes.max()),
            "l_bound_max": int(l_bound.max()), "his_cells": float(cells.sum()),
            "his_arc_comm": float((arcs_k[multi] * l_bound[multi]).sum()),
            "his_cell_log": float((cells * np.log2(l_bound[multi] + 1.0)).sum()),
            "max_component_cells": float(cells.max(initial=0.0))}


def _louvain_seconds(f: dict) -> float:
    c = COEF
    return (c["nx_build_sec_per_arc"] + c["louvain_sec_per_arc"]) * f["arcs"] \
        + (c["nx_build_sec_per_node"] + c["louvain_sec_per_node"]) * f["n"]


def _his_seconds(f: dict) -> float:
    c = COEF
    return HIS_ITERATIONS * (c["his_sec_per_arc_comm"] * f["his_arc_comm"] + c["his_sec_per_cell_log"] * f["his_cell_log"])


def estimate(graph: dict, method: str, f: dict | None = None) -> dict:
    c = COEF
    f = features(graph) if f is None else f
    n, m, arcs = f["n"], f["m"], f["arcs"]
    louvain = _louvain_seconds(f)
    parts = {"graph_load": c["load_sec_per_edge"] * m + c["load_sec_per_node"] * n,
             "domain_check": c["domain_sec_per_arc"] * arcs, "louvain_compute": louvain,
             "louvain_oracle_reproduction": louvain, "rows": c["sec_per_row"] * n, "fixed": c["base_seconds"]}
    if method == "HIS":
        his = _his_seconds(f)
        parts.update({"pagerank": 2.0e-7 * arcs * 200 + 1e-6 * n, "his_native": his,
                      "oracle_pagerank_networkx": 4.0e-7 * arcs * 100 + 2e-6 * n,
                      "oracle_his_independent": ORACLE_HIS_FACTOR * his})
        method_bytes = c["his_bytes_per_cell"] * f.get("max_component_cells", 0.0)
    elif method == "MaxD_objective_restricted":
        parts.update({"native_evaluator_calls": n * (c["maxd_sec_per_call"] + c["maxd_sec_per_call_edge"] * m),
                      "oracle_recount": 3.0e-6 * m + 2.0e-6 * n})
        method_bytes = 64 * m
    else:
        raise ValueError(method)
    seconds = SAFETY * sum(parts.values())
    graph_bytes = c["graph_bytes_per_edge"] * m + c["graph_bytes_per_node"] * n
    nx_bytes = 2 * (c["nx_bytes_per_arc"] * arcs + c["nx_bytes_per_node"] * n)   # graph + Louvain's internal copy
    rss_parts = {"base": c["base_bytes"], "graph": graph_bytes, "networkx_louvain_phase": nx_bytes,
                 "method_arrays": method_bytes, "rows": c["bytes_per_row"] * n,
                 "load_transient_peak_(max_not_sum)": c["base_bytes"] + c["load_transient_bytes_per_edge"] * m
                 + c["graph_bytes_per_node"] * n}
    steady = c["base_bytes"] + graph_bytes + max(nx_bytes, method_bytes) + rss_parts["rows"]
    rss = int(SAFETY_RSS * max(rss_parts["load_transient_peak_(max_not_sum)"], steady))
    return {"work_units": int(arcs + n + f["his_arc_comm"]), "est_seconds": float(round(seconds, 3)),
            "est_peak_rss_bytes": rss, "est_output_bytes": int(n * 400),
            "model": {"method": method, "features": f, "seconds_parts": {k: round(v, 3) for k, v in parts.items()},
                      "rss_parts": {k: int(v) for k, v in rss_parts.items()}, "safety": SAFETY,
                      "safety_rss": SAFETY_RSS, "l_proxy": f"min(n_K, ceil({L_FACTOR}*min(sqrt(2 m_K), 2 sqrt(n_K)))+2)",
                      "calibration": "p4_impl/community/evidence/pilot_*.json"}}


def features_from_counts(n: int, m: int) -> dict:
    """REPORTING APPROXIMATION ONLY (the supervisor calls estimate(graph)): window counts from the network manifest,
    treated as ONE connected component, for windows this lane must not load (CPC_group: 8-40 M edges)."""
    lp = float(min(n, math.ceil(L_FACTOR * min(math.sqrt(2.0 * m), 2.0 * math.sqrt(n))) + 2))
    cells = n * lp
    return {"n": n, "m": m, "arcs": 2 * m, "components": 1, "max_component": n, "l_bound_max": int(lp),
            "his_cells": cells, "his_arc_comm": 2.0 * m * lp, "his_cell_log": cells * math.log2(lp + 1.0),
            "max_component_cells": cells}
