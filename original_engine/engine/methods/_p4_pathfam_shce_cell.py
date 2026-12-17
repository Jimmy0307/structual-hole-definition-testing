"""P4 lane "pathfam": plugin-shaped functions for ONE GH20 SHCE parameter set (NOT a plugin; no METHOD_ID).

R1-Q1 requires one cell per parameter set (own parameter hash, own receipt, never two settings in one cell).  The
mapping of the five registry method IDs (SHCE_longer_distance, SHCE_dmax2_scenarios, bonding_utility_scenario,
bridging_utility_scenario, cost_gamma_delta_sensitivity) onto the six primary (eta, gamma) sets and the dmax = 2
sensitivity grid is NOT fixed by the registry or the decision; it is an open researcher question.  Once fixed, each
plugin file is a thin wrapper:  PARAMETERS = SH.parameter_set(...);  compute_chunk -> compute_chunk(graph, egos, p, PARAMETERS)

Oracle (independent code paths):
  (a) Sb of EVERY node from scipy csgraph unweighted shortest paths (C BFS), compared with the engine;
  (b) per-source dependency vectors (intermediary benefit) from a pure-Python Brandes accumulation with the GH20
      target weight delta^(d-1)/(d-1) for seeded sources (all sources when the time budget allows -> full Hb check);
  (c) global GH20 identity 1^T S b = 1^T H b (PDF p. 12: "the application of either matrix yields the same total value");
  (d) native shce_geodesic.shce_geodesic_payoff (explicit geodesic enumeration) on components of <= 64 nodes and
      NetworkX all_shortest_paths on seeded low-path-count sources;
  (e) SHCE / cost-factor re-evaluation of every row from (k, Sb, Hb) and 2m.
"""
from __future__ import annotations

import math
import random
import sys
import time
from collections import deque
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_pathfam_common as K  # noqa: E402
import _p4_pathfam_estimate as E  # noqa: E402
import _p4_pathfam_shce as SH  # noqa: E402

NATIVES = ("shce_geodesic", "shce_two_step")
DOMAIN = K.domain()
OUTPUT_COLUMNS = SH.OUTPUT_COLUMNS
TOLERANCE = 1e-9                 # relative, stated in advance (float accumulation order differs between paths)
BRANDES_SECONDS = 240.0
NATIVE_SECONDS = 15.0
NX_SECONDS = 15.0
NX_PATH_CAP = 20000


def domain_check(graph: dict) -> list[str]:
    failures = K.domain_failures(graph, DOMAIN, NATIVES)
    if not failures and graph.get("edge_count", 0) == 0:
        failures.append("SHCE_EMPTY_GRAPH_COST_NORMALISER_UNDEFINED")   # 1^T A 1 = 0 (native raises)
    return failures


def compute_chunk(graph: dict, ego_indices, parameters: dict, frozen: dict) -> list[dict]:
    C.check_parameters(parameters, frozen)
    failures = K.native_failures(NATIVES)
    if failures:
        raise ImportError(";".join(failures))
    return SH.shce_rows(graph, C.check_ego_indices(graph, ego_indices), frozen)


def brandes_python(adjacency, source: int, delta: float, dmax: int) -> tuple[float, dict]:
    """Independent pure-Python BFS + Brandes dependency accumulation for one source."""
    dist = {source: 0}
    sigma = {source: 1}
    preds: dict[int, list[int]] = {source: []}
    order = []
    q = deque([source])
    while q:
        v = q.popleft()
        order.append(v)
        if dist[v] == dmax:
            continue
        for w in adjacency[v]:
            if w not in dist:
                dist[w] = dist[v] + 1
                sigma[w] = 0
                preds[w] = []
                q.append(w)
            if dist[w] == dist[v] + 1:
                sigma[w] += sigma[v]
                preds[w].append(v)
    sb = math.fsum(delta ** (d - 1) for d in dist.values() if d >= 2)
    dep = {v: 0.0 for v in order}
    for w in reversed(order):
        d = dist[w]
        weight = delta ** (d - 1) / (d - 1) if d >= 2 else 0.0
        for v in preds[w]:
            dep[v] += sigma[v] / sigma[w] * (weight + dep[w])
    dep[source] = 0.0
    return sb, dep


def oracle(graph: dict, rows: list[dict], frozen: dict, *, sample_seed: int = 20261208) -> dict:
    import numpy as np
    from scipy.sparse import csgraph

    delta, dmax, gamma, eta = frozen["delta"], frozen["dmax"], frozen["gamma"], frozen["eta"]
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    n = len(degree)
    coverage_ok = len(by_index) == n and all(by_index[i]["degree"] == degree[i] for i in by_index)
    A = K.csr(graph)
    _, labels, members = K.components(graph)
    Sb = np.asarray([by_index[i]["Sb"] for i in range(n)])
    Hb = np.asarray([by_index[i]["Hb"] for i in range(n)])
    two_m = float(sum(degree))
    cost = (two_m + math.fsum(Sb.tolist())) / two_m
    err_formula = 0.0
    for i in range(n):
        row = by_index[i]
        k = degree[i]
        expected = k + gamma * row["Sb"] + (1 - gamma) * row["Hb"] - eta * cost * k
        err_formula = max(err_formula, K.rel_err(row["SHCE"], expected), K.rel_err(row["cost_factor"], cost))
    # (a) Sb of every node via csgraph BFS
    weights = np.zeros(dmax + 2)
    for d in range(2, dmax + 1):
        weights[d] = delta ** (d - 1)
    err_sb = 0.0
    for nodes in members:
        if nodes.size < 3:
            err_sb = max(err_sb, float(np.abs(Sb[nodes]).max(initial=0.0)), float(np.abs(Hb[nodes]).max(initial=0.0)))
            continue
        Ac = A[nodes][:, nodes].tocsr()
        for s in range(0, nodes.size, 512):
            D = csgraph.shortest_path(Ac, directed=False, unweighted=True, indices=np.arange(s, min(nodes.size, s + 512)))
            Di = np.where(np.isfinite(D) & (D <= dmax), D, dmax + 1).astype(np.int64)
            ref = weights[Di].sum(axis=1)
            got = Sb[nodes[s:s + 512]]
            err_sb = max(err_sb, float((np.abs(got - ref) / np.maximum(1.0, np.abs(ref))).max(initial=0.0)))
    # (b) pure-Python Brandes per source (seeded order; full Hb if the budget covers every source)
    adjacency = graph["adjacency"]
    sources = [i for i in range(n) if members[labels[i]].size >= 3]
    random.Random(sample_seed + 61).shuffle(sources)
    t0, checked_src, err_dep = time.perf_counter(), 0, 0.0
    hb_ref = np.zeros(n)
    for s in sources:
        if time.perf_counter() - t0 > BRANDES_SECONDS:
            break
        sb_ref, dep_ref = brandes_python(adjacency, s, delta, dmax)
        sb_eng, dep_eng = SH.source_dependencies(graph, s, delta, dmax)
        err_dep = max(err_dep, K.rel_err(sb_eng, sb_ref))
        for v, value in dep_ref.items():
            hb_ref[v] += value
            err_dep = max(err_dep, abs(dep_eng[v] - value) / max(1.0, abs(value)))
        checked_src += 1
    full_hb = checked_src == len(sources)
    err_hb = float((np.abs(Hb - hb_ref) / np.maximum(1.0, np.abs(hb_ref))).max(initial=0.0)) if full_hb else None
    # (c) GH20 identity 1^T S b = 1^T H b
    sum_s, sum_h = math.fsum(Sb.tolist()), math.fsum(Hb.tolist())
    err_identity = abs(sum_s - sum_h) / max(1.0, abs(sum_s))
    # (d) native shce_geodesic on small components (<= 64 nodes) + NetworkX on low-path-count sources
    native = K.load_native("shce_geodesic")
    small = [m for m in members if 3 <= m.size <= 64]
    random.Random(sample_seed + 67).shuffle(small)
    t0, native_comp, err_native = time.perf_counter(), 0, 0.0
    for nodes in small:
        if time.perf_counter() - t0 > NATIVE_SECONDS:
            break
        dense = A[nodes][:, nodes].toarray()
        out = native.shce_geodesic_payoff(dense, np.ones(nodes.size), delta, dmax, gamma, eta)
        err_native = max(err_native,
                         float((np.abs(out["S"].sum(axis=1) - Sb[nodes]) / np.maximum(1.0, np.abs(Sb[nodes]))).max()),
                         float((np.abs(out["H"].sum(axis=1) - Hb[nodes]) / np.maximum(1.0, np.abs(Hb[nodes]))).max()))
        native_comp += 1
    t0, nx_checked, err_nx = time.perf_counter(), 0, 0.0
    for s in sources:
        if time.perf_counter() - t0 > NX_SECONDS:
            break
        if not SH.geodesic_path_budget(graph, s, dmax, NX_PATH_CAP):
            continue
        sb_ref, dep_ref = SH.nx_source_reference(graph, s, delta, dmax)
        sb_eng, dep_eng = SH.source_dependencies(graph, s, delta, dmax)
        err_nx = max(err_nx, K.rel_err(sb_eng, sb_ref), max((abs(dep_eng[v] - x) / max(1.0, abs(x))
                                                             for v, x in dep_ref.items()), default=0.0))
        nx_checked += 1
    errors = [err_formula, err_sb, err_dep, err_identity, err_native, err_nx] + ([err_hb] if err_hb is not None else [])
    max_err = max(errors)
    ok = coverage_ok and max_err <= TOLERANCE and checked_src > 0
    return C.oracle_result(ok, n if coverage_ok else 0, max_err, TOLERANCE,
                           "Sb of every node via scipy csgraph BFS; per-source pure-Python Brandes dependencies "
                           "(full Hb when budget covers all sources); GH20 identity 1'Sb = 1'Hb; native shce_geodesic "
                           "on components <= 64 nodes; NetworkX all_shortest_paths on low-path-count sources", {
                               "layer": L.graph_layer(graph), "parameters": frozen,
                               "parameter_sha256": K.canonical_sha256(frozen),
                               "network_fingerprint_sha256": graph.get("network_fingerprint_sha256"),
                               "err_formula": err_formula, "err_Sb_all_nodes": err_sb, "err_source_dependencies": err_dep,
                               "brandes_sources_checked": checked_src, "sources_total": len(sources),
                               "Hb_full_check": full_hb, "err_Hb_full": err_hb, "sum_Sb": sum_s, "sum_Hb": sum_h,
                               "err_identity": err_identity, "native_components_checked": native_comp,
                               "err_native": err_native, "networkx_sources_checked": nx_checked, "err_networkx": err_nx,
                               "row_coverage_and_degree_ok": bool(coverage_ok)})


def estimate_work(graph: dict, frozen: dict) -> dict:
    return E.estimate(graph, "SHCE", dmax=frozen["dmax"])
