"""Plugin: global_betweenness_approximate (researcher decision R2-Q3, 2026-12-09) -- a method id SEPARATE from
global_betweenness_exact; the exact Freeman/Brandes definition is not changed.

Brandes-Pich pivot sampling as implemented by NetworkX 3.6.1 betweenness_centrality(G, k=min(1000, n), seed=42,
weight=None, endpoints=False) on the binary undirected projection (unweighted shortest paths only; weighted
distance semantics are not frozen, so no weighted layer is declared).  See _p4_descbetw_betweenness for the exact
estimator and rescale.  k = n (every CPC_subclass window) is the exact Freeman betweenness.
Recorded per cell: canonical node order (harness node index = rank of sorted node_id), pivot ids (is_pivot,
pivot_rank columns; full ordered list + sample sha256 in the oracle report), NetworkX version (pinned: domain_check
fails if the installed version differs, because the rescale convention is version-specific), graph fingerprint and
parameter hash (harness manifest/receipt), component pivot coverage (R2-Q3(7)): a zero estimate is labelled
STRUCTURAL_ZERO_DEGREE_LE_1 / EXACT_ZERO_ALL_SOURCES / SAMPLING_ZERO_COMPONENT_WITHOUT_PIVOT /
ZERO_IN_SAMPLED_COMPONENT_UNRESOLVED and is never "no brokerage opportunity" by itself.
Accuracy gate (R2-Q3(4)/(8)): p4_impl/descbetw/accuracy (criteria frozen before the comparison was run); a failed
gate means APPROXIMATION_INCONCLUSIVE and the method is not proposed for the addendum.
Oracle: pivot reproduction + sample hash; every node's estimate re-derived from D with the NetworkX factors;
Brandes distance identity sum_v D(v) = sum_{s,t} (d(s,t) - 1) with scipy csgraph distances for ALL pivots; exact
per-pivot dependency vectors of seeded pivots by an independent DAG-arc accumulation; full NetworkX parity (and the
native Freeman code when k = n) on graphs with n <= 3,000.
"""
from __future__ import annotations

import math
import random
import sys
import time
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_c1b_estimate as E  # noqa: E402
import _p4_descbetw_betweenness as B  # noqa: E402
import _p4_descbetw_common as D  # noqa: E402

METHOD_ID = "global_betweenness_approximate"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVES = ("native_freeman_betweenness",)
LAYERS = (D.ASSIGNEE, *D.CPC_ONE_MODE)
DOMAIN = D.one_mode_domain(LAYERS, distance="unweighted_hop_count")
PARAMETERS = {
    "formula_version": "BRANDES_PICH_PIVOT_SAMPLING_NETWORKX_3_6_1_BETWEENNESS_CENTRALITY",
    "pivot_count_rule": "k = min(1000, n); k == n -> all nodes (exact Freeman/Brandes)",
    "pivot_cap": B.PIVOT_CAP,
    "seed": B.SEED,
    "sampler": "random.Random(42).sample(list(range(n)), k)",
    "canonical_node_order": "harness node index = rank of sorted node_id",
    "networkx_version": B.NX_VERSION_FROZEN,
    "endpoints": False,
    "weight": None,
    "rescale": "networkx_3_6_1__rescale_endpoints_false_pivot_conditioned",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
}
SOURCE = D.source_block(
    METHOD_ID, NATIVES,
    formula_source="Researcher decision R2-Q3; Brandes & Pich (2007) pivot sampling as implemented in NetworkX 3.6.1 "
                   "betweenness_centrality (k, seed) [Brandes & Pich PDF NOT available locally]; exact definition "
                   "Freeman (1977) p. 37 (p4_lane_c/methods/work/freeman77.txt)",
    definition="D(v) = sum_{s in pivots, s != v} delta_s(v); raw = N D/(2k) (non-pivot) or N D/(2(k-1)) (pivot), "
               "N = n-1; normalized = D/(k(N-1)) or D/((k-1)(N-1)); k = n: raw = D/2, normalized = D/((n-1)(n-2))",
    applies_to="one_mode_undirected_binary projections (unweighted hop distance); weighted, directed, two-mode NOT declared",
    native_function="native_freeman_betweenness.freeman_point_betweenness (oracle when k = n, n <= 3,000)",
    binding="PORT:single-source Brandes dependency restricted to pivots (_p4_descbetw_betweenness)",
    notes="Separate method id from global_betweenness_exact; never claimed equivalent to exact unless the frozen "
          "accuracy gate passes.", role=None, decision_items="R2-Q3")
OUTPUT_COLUMNS = ["node_id", "degree", "is_pivot", "pivot_rank", "component_size", "component_pivot_count",
                  "pivot_dependency_sum", "betweenness_estimate", "betweenness_estimate_normalized",
                  "estimate_zero_reason"]
TOLERANCE = B.REL_TOL
NX_FULL_MAX_N = 3000
INDEPENDENT_PIVOTS = 3
INDEPENDENT_SECONDS = 240.0

_CACHE: dict = {"key": None, "value": None}


def domain_check(graph: dict) -> list[str]:
    import networkx as nx

    failures = D.one_mode_failures(graph, DOMAIN, NATIVES)
    if not failures and nx.__version__ != B.NX_VERSION_FROZEN:
        failures.append(f"NETWORKX_VERSION_MISMATCH:{nx.__version__}!={B.NX_VERSION_FROZEN}")
    return failures


def _zero_reason(raw: float, degree: int, exact: bool, comp_pivots: int) -> str | None:
    if raw > 0:
        return None
    if degree <= 1:
        return "STRUCTURAL_ZERO_DEGREE_LE_1"
    if exact:
        return "EXACT_ZERO_ALL_SOURCES"
    if comp_pivots == 0:
        return "SAMPLING_ZERO_COMPONENT_WITHOUT_PIVOT"
    return "ZERO_IN_SAMPLED_COMPONENT_UNRESOLVED"


def full_result(graph: dict) -> dict:
    """Whole-graph estimate (computed once per adjacency object, then sliced by compute_chunk)."""
    import numpy as np

    key = (id(graph["adjacency"]), len(graph["adjacency"]))
    if _CACHE["key"] == key:
        return _CACHE["value"]
    n = len(graph["node_ids"])
    A = B.csr_matrix(graph["adjacency"])
    pivots, exact = B.canonical_pivots(n)
    t0 = time.perf_counter()
    res = B.dependency_sum(A, pivots)
    comps = res["components"]
    raw, norm, is_pivot, factors = B.estimate_columns(res["D"], pivots, exact, n)
    comp_pivots = np.bincount(comps.label[pivots], minlength=comps.count) if pivots else np.zeros(comps.count, int)
    rank = np.full(n, -1, dtype=np.int64)
    rank[pivots] = np.arange(len(pivots))
    value = {"A": A, "pivots": pivots, "exact": exact, "D": res["D"], "raw": raw, "norm": norm,
             "is_pivot": is_pivot, "rank": rank, "factors": factors, "comps": comps,
             "comp_size": comps.size[comps.label], "comp_pivots": comp_pivots[comps.label],
             "levels_max": res["levels_max"], "kernel_seconds": time.perf_counter() - t0,
             "sample_sha256": B.sample_sha256(graph["node_ids"], pivots)}
    _CACHE.update(key=key, value=value)
    return value


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    egos = C.check_ego_indices(graph, ego_indices)
    r = full_result(graph)
    ids, degree = graph["node_ids"], graph["degree"]
    rows = []
    for i in egos:
        raw = float(r["raw"][i])
        rows.append({"node_id": ids[i], "degree": degree[i], "is_pivot": bool(r["is_pivot"][i]),
                     "pivot_rank": int(r["rank"][i]) if r["rank"][i] >= 0 else None,
                     "component_size": int(r["comp_size"][i]), "component_pivot_count": int(r["comp_pivots"][i]),
                     "pivot_dependency_sum": float(r["D"][i]), "betweenness_estimate": raw,
                     "betweenness_estimate_normalized": float(r["norm"][i]),
                     "estimate_zero_reason": _zero_reason(raw, degree[i], r["exact"], int(r["comp_pivots"][i]))})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _rel(a: float, b: float) -> float:
    if a is None or b is None or not (math.isfinite(a) and math.isfinite(b)):
        return math.inf
    return abs(a - b) / max(1.0, abs(b))


def coverage_summary(r: dict, n: int) -> dict:
    import numpy as np

    comps = r["comps"]
    comp_piv = np.bincount(comps.label[r["pivots"]], minlength=comps.count) if r["pivots"] else np.zeros(comps.count)
    big = comps.size >= 3
    return {"components": int(comps.count), "components_size_ge_3": int(big.sum()),
            "components_size_ge_3_without_pivot": int((big & (comp_piv == 0)).sum()),
            "nodes_in_components_with_pivot": int(comps.size[comp_piv > 0].sum()),
            "node_coverage_fraction": float(comps.size[comp_piv > 0].sum() / n) if n else None,
            "nodes_in_size_ge_3_components_without_pivot": int(comps.size[big & (comp_piv == 0)].sum()),
            "largest_component_size": int(comps.size.max(initial=0)),
            "largest_component_pivots": int(comp_piv[int(np.argmax(comps.size))]) if comps.count else 0}


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import networkx as nx
    import numpy as np
    from scipy.sparse import csgraph

    n, degree = len(graph["node_ids"]), graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == n and all(by_index[i]["degree"] == degree[i] for i in by_index)
    pivots, exact = B.canonical_pivots(n)                        # independent re-draw
    r = full_result(graph)
    rank_obs = {i: by_index[i]["pivot_rank"] for i in by_index if by_index[i]["is_pivot"]}
    pivots_ok = (sorted(rank_obs, key=rank_obs.get) == pivots and pivots == r["pivots"]
                 and B.sample_sha256(graph["node_ids"], pivots) == r["sample_sha256"])
    f = B.scales(n, len(pivots), exact)
    D_obs = np.asarray([by_index[i]["pivot_dependency_sum"] for i in range(n)]) if coverage_ok else np.zeros(n)
    max_err = 0.0 if coverage_ok else math.inf
    struct_bad = 0
    pivot_set = set(pivots)
    for i in range(n) if coverage_ok else ():
        row = by_index[i]
        piv = i in pivot_set
        max_err = max(max_err, _rel(row["betweenness_estimate"], D_obs[i] * (f["raw_pivot"] if piv else f["raw_other"])),
                      _rel(row["betweenness_estimate_normalized"],
                           D_obs[i] * (f["norm_pivot"] if piv else f["norm_other"])))
        if degree[i] <= 1 and row["pivot_dependency_sum"] != 0.0:
            struct_bad += 1
    if coverage_ok and not np.array_equal(D_obs, r["D"]):
        max_err = math.inf
    # Brandes distance identity over ALL pivots (independent C BFS distances)
    identity_ref = B.distance_identity(r["A"], pivots)
    identity_obs = math.fsum(D_obs.tolist())
    identity_err = abs(identity_obs - identity_ref) / max(1.0, abs(identity_ref))
    # exact per-pivot dependency vectors of seeded pivots, independent DAG accumulation
    rng = random.Random(sample_seed + 67)
    chosen = sorted(rng.sample(pivots, min(INDEPENDENT_PIVOTS, len(pivots))))
    big = max(pivots, key=lambda p: (r["comp_size"][p], -p)) if pivots else None
    if big is not None and big not in chosen:
        chosen.append(big)
    per_pivot_err, per_pivot_done, t0 = 0.0, 0, time.perf_counter()
    for s in chosen:
        if time.perf_counter() - t0 > INDEPENDENT_SECONDS and per_pivot_done:
            break
        dist_row = csgraph.shortest_path(r["A"], directed=False, unweighted=True, indices=[s])[0]
        ref = B.independent_dependency(r["A"], s, dist_row)
        comp = int(r["comps"].label[s])
        if r["comps"].size[comp] <= 2:
            got = np.zeros(n)
        else:
            M, idx = r["comps"].sub(comp)
            loc, _ = B.single_source_dependency(M, s if idx is None else int(np.searchsorted(idx, s)))
            got = loc if idx is None else np.zeros(n)
            if idx is not None:
                got[idx] = loc
        per_pivot_err = max(per_pivot_err, float(np.max(np.abs(got - ref) / np.maximum(1.0, np.abs(ref)))) if n else 0.0)
        per_pivot_done += 1
    nx_err, native_err, nx_done = 0.0, 0.0, False
    if n <= NX_FULL_MAX_N:
        G = nx.Graph()
        G.add_nodes_from(range(n))
        G.add_edges_from((a, b) for a, nb in enumerate(graph["adjacency"]) for b in nb if a < b)
        ref = nx.betweenness_centrality(G, k=min(B.PIVOT_CAP, n), normalized=False, seed=B.SEED)
        refn = nx.betweenness_centrality(G, k=min(B.PIVOT_CAP, n), normalized=True, seed=B.SEED)
        nx_err = max((max(_rel(by_index[i]["betweenness_estimate"], ref[i]),
                          _rel(by_index[i]["betweenness_estimate_normalized"], refn[i])) for i in range(n)), default=0.0)
        nx_done = True
        if exact and n:
            native = D.load_native("native_freeman_betweenness")
            dense = r["A"].toarray().astype(np.int8)
            fb = native.freeman_point_betweenness(dense)
            native_err = max(_rel(by_index[i]["betweenness_estimate"], float(fb[i])) for i in range(n))
    max_err = max(max_err, identity_err, per_pivot_err, nx_err, native_err)
    ok = coverage_ok and pivots_ok and struct_bad == 0 and max_err <= TOLERANCE and per_pivot_done > 0 or (
        n == 0 and coverage_ok)
    return C.oracle_result(bool(ok), n, max_err, TOLERANCE,
                           "pivot re-draw + sample hash; NetworkX 3.6.1 rescale re-derivation on every node; Brandes "
                           "distance identity over all pivots (scipy csgraph BFS); independent DAG-arc dependency "
                           "vectors for seeded pivots; full NetworkX (and native Freeman when k = n) for n <= 3,000", {
                               "layer": L.graph_layer(graph), "n": n, "k": len(pivots), "exact_all_sources": exact,
                               "pivot_ids": [graph["node_ids"][p] for p in pivots] if not exact else "ALL_NODES",
                               "pivot_sample_sha256": r["sample_sha256"], "pivots_reproduced": bool(pivots_ok),
                               "networkx_version": nx.__version__, "rescale_factors": f,
                               "distance_identity_rel_error": identity_err, "per_pivot_checked": per_pivot_done,
                               "per_pivot_max_rel_error": per_pivot_err, "networkx_full_parity": nx_done,
                               "networkx_max_rel_error": nx_err, "native_freeman_max_rel_error": native_err,
                               "structural_zero_failures": struct_bad, "kernel_seconds": round(r["kernel_seconds"], 3),
                               "bfs_levels_max": r["levels_max"], "pivot_coverage": coverage_summary(r, n)})


# ------------------------------------------------------------------------------------------------- estimate

KERNEL_SEC_PER_ARC = 3.0e-8        # per pivot per component arc (sparse products, forward + backward); pilot-calibrated
KERNEL_SEC_PER_NODE_LEVEL = 1.2e-8  # per pivot per component node per BFS level (vector ops)
ORACLE_SEC_PER_ARC = 6.0e-9         # csgraph BFS per pivot per component arc (distance identity)
INDEP_SEC_PER_ARC = 4.0e-7          # independent DAG accumulation per chosen pivot per arc (sort + bincount)
LEVELS_ASSUMED = 12


def work_features(graph: dict) -> dict:
    import numpy as np
    from scipy.sparse import csgraph

    n = len(graph["adjacency"])
    A = B.csr_matrix(graph["adjacency"])
    count, label = csgraph.connected_components(A, directed=False)
    size = np.bincount(label, minlength=count)
    arcs = np.bincount(label, weights=np.diff(A.indptr), minlength=count)
    pivots, exact = B.canonical_pivots(n)
    piv = np.asarray(pivots, dtype=np.int64)
    eligible = size[label[piv]] > 2 if piv.size else np.zeros(0, bool)
    return {"n": n, "arcs": int(A.nnz), "k": len(pivots), "exact": exact,
            "pivot_component_arcs": float(arcs[label[piv]][eligible].sum()) if piv.size else 0.0,
            "pivot_component_nodes": float(size[label[piv]][eligible].sum()) if piv.size else 0.0,
            "largest_component_arcs": float(arcs.max(initial=0))}


def estimate_work(graph: dict) -> dict:
    """Harness load + domain walk (C1b calibrated one-mode model) + kernel + oracle; pivots are deterministic so the
    work is summed over the real pivot set."""
    f = work_features(graph)
    c = E.ONE_MODE
    n, m, arcs = f["n"], f["arcs"] // 2, f["arcs"]
    kernel = (KERNEL_SEC_PER_ARC * f["pivot_component_arcs"]
              + KERNEL_SEC_PER_NODE_LEVEL * LEVELS_ASSUMED * f["pivot_component_nodes"])
    oracle = (ORACLE_SEC_PER_ARC * f["pivot_component_arcs"] + INDEP_SEC_PER_ARC * 4 * f["largest_component_arcs"]
              + (90.0 if n <= NX_FULL_MAX_N else 0.0))
    parts = {"graph_load": c["load_sec_per_edge"] * m + c["load_sec_per_node"] * n,
             "domain_check": c["domain_sec_per_arc"] * arcs, "csr_build": 1.0e-7 * arcs, "kernel": kernel,
             "rows": c["sec_per_row"] * n, "oracle": oracle, "fixed": c["base_seconds"]}
    seconds = E.SAFETY * sum(parts.values())
    graph_bytes = c["graph_bytes_per_edge"] * m + c["graph_bytes_per_node"] * n
    load_peak = c["base_bytes"] + c["load_transient_bytes_per_edge"] * m + c["graph_bytes_per_node"] * n
    work_bytes = 12 * arcs + 8 * arcs + 120 * n                   # CSR (float64 + int32) + slicing transient + vectors
    oracle_bytes = 32 * 8 * n + 40 * arcs                          # distance batch + DAG arc arrays (one pivot)
    steady = c["base_bytes"] + graph_bytes + work_bytes + max(c["bytes_per_row"] * n, oracle_bytes)
    rss = int(E.SAFETY_RSS * max(load_peak, steady))
    return {"work_units": int(f["pivot_component_arcs"] + arcs), "est_seconds": float(round(seconds, 3)),
            "est_peak_rss_bytes": rss, "est_output_bytes": int(n * 350),
            "model": {"features": f, "seconds_parts": {k: round(v, 3) for k, v in parts.items()},
                      "safety": E.SAFETY, "safety_rss": E.SAFETY_RSS,
                      "calibration": "p4_impl/descbetw/pilot (kernel); C1b one-mode load model"}}
