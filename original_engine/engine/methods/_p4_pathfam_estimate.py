"""P4 lane "pathfam" resource preflight (NOT a plugin; no METHOD_ID).

estimate_work must cover the WHOLE cell process the harness runs (graph load + domain_check + compute + rows/merge +
oracle) because the harness caps (default 4 GiB RSS / 1,800 s wall; 12 GiB RSS tier for CPC_group_projection only)
apply to that process.  Work features are exact functions of the loaded graph (degree sequence + connected
components; no sampling).  Coefficients were calibrated on the bounded resource pilots recorded in
p4_impl/pathfam/pilot/*.json (CPC_subclass_projection and assignee_projection, smallest and largest windows) and carry
safety factors.  A cell whose estimate exceeds a cap is meant to be BLOCKED by the harness preflight.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p4_pathfam_common as K  # noqa: E402
import _p4_pathfam_paths as PP  # noqa: E402

SAFETY = 2.0
SAFETY_RSS = 1.3
SKIP_SAMPLING_SECONDS = 1800.0
MIB = 1024 * 1024

BASE = {  # graph load / domain / rows (C1b one-mode calibration on the same harness loader), fixed costs
    "load_sec_per_edge": 1.5e-6, "load_sec_per_node": 4.0e-6, "domain_sec_per_arc": 8.0e-7,
    "graph_bytes_per_edge": 185, "graph_bytes_per_node": 400, "load_transient_bytes_per_edge": 290,
    "setgraph_bytes_per_arc": 70, "csr_bytes_per_arc": 24, "sec_per_row": 2.0e-5, "bytes_per_row": 1500,
    "base_bytes": 380 * MIB, "base_seconds": 4.0, "features_sec_per_arc": 3.0e-7,
}
COEF = {
    # shortest_bypass_rho: common-neighbour block products + pair loop ~ sum_k2; ego-deleted component slicing +
    # csgraph BFS ~ (1 + alters needing a BFS) * component arcs, measured EXACTLY on a seeded ego sample (top-degree
    # egos + uniform sample, extrapolated); oracle reference BFS ~ k_i * component arcs over the oracle-selected egos
    "bypass_sec_per_k2": 7.0e-7, "bypass_sec_per_bfs_unit": 7.0e-8, "bypass_sec_per_node": 2.0e-5,
    "bypass_oracle_budget": 30.0 + 20.0, "bypass_oracle_sec_per_ref_unit": 1.0e-9,
    "bypass_sample_uniform": 300, "bypass_sample_top": 10,
    # walk_discounted_quality: dense inverse c^3 (c <= 2000) / sparse LU solves ~ c^2 per large component;
    # per-ego extraction ~ (k+1)^2 + pairs python loop
    "walk_sec_per_dense_c3": 4.0e-10, "walk_sec_per_sparse_c2": 4.5e-7, "walk_sec_per_pair": 2.0e-6,
    "walk_sec_per_k2": 2.0e-7, "walk_sec_per_node": 2.0e-5, "walk_spectrum_sec_per_dense_c3": 2.0e-9,
    "walk_oracle_budget": 120.0 + 300.0 + 600.0,
    # SHCE: per group of c nodes / a arcs: c sources x levels x (a + 12 c) dense-batch work
    "shce_sec_per_unit": 4.5e-9, "shce_levels_floor": 4,
    "shce_oracle_seconds": 240.0 + 15.0 + 15.0, "shce_oracle_sb_factor": 1.0,
}


def _components_profile(graph: dict) -> dict:
    import numpy as np

    A = K.csr(graph)
    k = np.diff(A.indptr).astype(np.int64)
    _, labels, members = K.components(graph)
    sizes = np.asarray([m.size for m in members], dtype=np.int64)
    arcs = np.bincount(labels, weights=k, minlength=len(members)).astype(np.int64)
    big = sizes >= 3
    dense = big & (sizes <= PP.DENSE_COMPONENT_MAX)
    sparse_ = sizes > PP.DENSE_COMPONENT_MAX
    return {"dense_c3": float((sizes[dense].astype(np.float64) ** 3).sum()),
            "sparse_c2": float((sizes[sparse_].astype(np.float64) ** 2).sum()),
            "largest_component": int(sizes.max(initial=0)),
            "largest_component_arcs": int(arcs.max(initial=0)),
            "k_comp_arcs_k_ge_2": float((k * arcs[labels] * (k >= 2)).sum())}


def _sweep_depth(A, nodes) -> int:
    """2 x double-sweep BFS depth of a component (>= eccentricity of every node; upper bound on BFS levels)."""
    import numpy as np
    from scipy.sparse import csgraph

    if nodes.size <= 2:
        return int(nodes.size)
    Ac = A[nodes][:, nodes].tocsr()
    d = csgraph.shortest_path(Ac, directed=False, unweighted=True, indices=[0])[0]
    far = int(np.argmax(np.where(np.isfinite(d), d, -1)))
    d = csgraph.shortest_path(Ac, directed=False, unweighted=True, indices=[far])[0]
    return int(2 * np.max(d[np.isfinite(d)])) + 1


def _bypass_units(graph: dict) -> dict:
    """Exact BFS work of compute_chunk for sampled egos (same common-neighbour test as _p4_pathfam_paths), extrapolated;
    oracle reference work over the oracle-selected egos (C.select_oracle_egos, same seed as the harness default)."""
    import numpy as np

    A = K.csr(graph)
    k = np.diff(A.indptr).astype(np.int64)
    _, labels, members = K.components(graph)
    arcs = np.bincount(labels, weights=k, minlength=len(members)).astype(np.float64)
    cand = np.flatnonzero(k >= 2)
    egos, _, _ = C.select_oracle_egos(graph, list(range(len(k))), 20261208)
    egos = np.asarray(egos, dtype=np.int64)
    sizes = np.asarray([m.size for m in members], dtype=np.float64)
    depth = {}
    for lab in np.unique(labels[egos]) if egos.size else []:
        depth[int(lab)] = _sweep_depth(A, members[int(lab)])
    lev = np.asarray([depth.get(int(lab), 1) for lab in labels[egos]], dtype=np.float64) if egos.size else np.zeros(0)
    ref_units = float((k[egos] * lev * (arcs[labels[egos]] + 8.0 * sizes[labels[egos]])).sum()) if egos.size else 0.0
    if not cand.size:
        return {"bfs_units": 0.0, "ref_units": ref_units, "sampled": 0}
    order = cand[np.argsort(-k[cand], kind="stable")]
    top = order[:COEF["bypass_sample_top"]]
    rest = order[COEF["bypass_sample_top"]:]
    rng = np.random.default_rng(20261208)
    uni = rng.choice(rest, size=min(COEF["bypass_sample_uniform"], rest.size), replace=False) if rest.size else rest

    def units(i: int) -> float:
        N = A.indices[A.indptr[i]:A.indptr[i + 1]]
        rows = A[N].tocsr()
        common = (rows @ rows.T).toarray()
        adj = rows[:, N].toarray()
        need = ((common == 1) & (adj == 0) & np.triu(np.ones_like(adj, dtype=bool), 1)).any(axis=1).sum()
        return float((1 + need) * arcs[labels[i]]) if need else 0.0

    top_u = sum(units(int(i)) for i in top)
    uni_u = [units(int(i)) for i in uni]
    est = top_u + (float(np.mean(uni_u)) * rest.size if uni_u else 0.0)
    return {"bfs_units": est, "ref_units": ref_units, "sampled": int(top.size + len(uni_u))}


def _shce_units(graph: dict, dmax: int) -> float:
    import numpy as np

    import _p4_pathfam_shce as SH

    A = K.csr(graph)
    k = np.diff(A.indptr).astype(np.int64)
    units = 0.0
    for group in SH._groups(graph):
        nodes = np.concatenate(group)
        c = float(nodes.size)
        a = float(k[nodes].sum())
        units += c * max(COEF["shce_levels_floor"], dmax) * (a + 12.0 * c)
    return units


def estimate(graph: dict, method: str, *, dmax: int | None = None) -> dict:
    c = COEF
    b = BASE
    f = K.degree_features(graph)
    prof = _components_profile(graph)
    n, m, arcs = f["n"], f["m"], f["arcs"]
    parts = {
        "graph_load": b["load_sec_per_edge"] * m + b["load_sec_per_node"] * n,
        "domain_check": b["domain_sec_per_arc"] * arcs,
        "features": b["features_sec_per_arc"] * arcs,
        "rows": b["sec_per_row"] * n,
        "fixed": b["base_seconds"],
    }
    rss_parts = {"base": b["base_bytes"], "graph": b["graph_bytes_per_edge"] * m + b["graph_bytes_per_node"] * n,
                 "set_graph_csr": (b["setgraph_bytes_per_arc"] + b["csr_bytes_per_arc"]) * arcs,
                 "rows": b["bytes_per_row"] * n}
    if method == "shortest_bypass_rho":
        if c["bypass_sec_per_k2"] * f["sum_k2"] > SKIP_SAMPLING_SECONDS:   # already far above any cap: no sampling
            bu = {"bfs_units": 0.0, "ref_units": 0.0, "sampled": 0, "skipped": "SUM_K2_TERM_ALONE_EXCEEDS_CAP"}
        else:
            bu = _bypass_units(graph)
        prof["bypass_units"] = bu
        compute = (c["bypass_sec_per_k2"] * f["sum_k2"] + c["bypass_sec_per_bfs_unit"] * bu["bfs_units"]
                   + c["bypass_sec_per_node"] * n)
        parts["compute"] = compute
        parts["oracle"] = c["bypass_oracle_sec_per_ref_unit"] * bu["ref_units"]
        budget = c["bypass_oracle_budget"]
        rss_parts["method"] = 3 * PP.BLOCK_CELLS * 8 + 4 * PP.BFS_SOURCE_BATCH * prof["largest_component"] * 8 \
            + 24 * prof["largest_component_arcs"] + 40 * f["pairs"] // max(1, n) * 0
        rss_parts["oracle"] = 3 * 128 * prof["largest_component"] * 8 + 200 * prof["largest_component_arcs"]
    elif method == "walk_discounted_quality":
        compute = (c["walk_sec_per_dense_c3"] * prof["dense_c3"] + c["walk_sec_per_sparse_c2"] * prof["sparse_c2"]
                   + c["walk_sec_per_pair"] * f["pairs"] + c["walk_sec_per_k2"] * f["sum_k2"]
                   + c["walk_sec_per_node"] * n + c["walk_spectrum_sec_per_dense_c3"] * prof["dense_c3"])
        parts["compute"] = compute
        parts["oracle"] = 0.0
        budget = c["walk_oracle_budget"]
        lc = prof["largest_component"]
        dense_w = 3 * min(lc, PP.DENSE_COMPONENT_MAX) ** 2 * 8
        sparse_w = (24 * f["sum_k2"] + 2 * PP.SOLVE_BLOCK * lc * 8 + 400 * prof["largest_component_arcs"]) \
            if lc > PP.DENSE_COMPONENT_MAX else 0
        rss_parts["method"] = dense_w + sparse_w
        rss_parts["oracle"] = 64 * lc * lc if lc <= 4000 else 6 * 8 * lc * min(lc, f["max_degree"])
    elif method == "SHCE":
        units = _shce_units(graph, dmax or 10)
        parts["compute"] = c["shce_sec_per_unit"] * units
        parts["oracle"] = c["shce_oracle_sb_factor"] * parts["compute"]
        budget = c["shce_oracle_seconds"]
        group_max = max(prof["largest_component"], 4000)
        rss_parts["method"] = 12 * 256 * group_max * 8 + 3 * 8 * n
        rss_parts["oracle"] = 300 * prof["largest_component_arcs"] if prof["largest_component"] <= 20000 else 0
    else:
        raise ValueError(method)
    # oracle time budgets are hard stops inside the oracle -> added once, without the safety factor
    seconds = SAFETY * sum(parts.values()) + budget
    load_peak = b["base_bytes"] + b["load_transient_bytes_per_edge"] * m + b["graph_bytes_per_node"] * n
    steady = rss_parts["base"] + rss_parts["graph"] + rss_parts["set_graph_csr"] + rss_parts["rows"] \
        + max(rss_parts["method"], rss_parts["oracle"])
    rss = int(SAFETY_RSS * max(load_peak, steady))
    return {"work_units": int(parts["compute"] * 1e6), "est_seconds": float(round(seconds, 3)), "est_peak_rss_bytes": rss,
            "est_output_bytes": int(n * 400),
            "model": {"method": method, "features": f, "components": prof,
                      "seconds_parts": {k: round(v, 3) for k, v in parts.items()},
                      "oracle_budget_seconds_unscaled": budget,
                      "rss_parts": {k: int(v) for k, v in rss_parts.items()}, "load_peak": int(load_peak),
                      "safety": SAFETY, "safety_rss": SAFETY_RSS,
                      "calibration": "p4_impl/pathfam/pilot (bounded pilots; see REPORT.md)"}}
