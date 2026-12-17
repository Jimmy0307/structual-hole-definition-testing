"""P4 lane "pathfam" GH20 SHCE engine (NOT a plugin; no METHOD_ID).  R1-Q1.

Source (Ghaffar & Hurley 2020, Comput Soc Netw 7:5; PDF sha256 68b4b594...):
  PDF p. 10   beta_w(l,u,v) = (1-gamma) delta^(l-1) b_v / ((l-1) m^l_uv)  for 0 < m^l_uv, l <= dmax
  PDF p. 11   s_wv = sum_{l=2..dmax} delta^(l-1) 1(m^l_wv > 0);  h_wv = sum_{l=2..dmax} delta^(l-1)/(l-1) sum_u f^l_uwv
  PDF p. 12   Eq. (3) mu = (A + gamma S + (1-gamma) H) b - A c;  b_v <- n b_v / sum_u b_u (if max b > 0)
  PDF p. 13   SHCE(delta, dmax, b, gamma, eta) = (A + gamma S + (1-gamma) H) b - eta (1^T (A+S) b / 1^T A 1) A 1
              (Table 1 prose says delta^l; the displayed derivation uses delta^(l-1): native and this engine follow
              the displayed derivation, as the registry formula record requires.)
  PDF pp. 18-19 empirical setting: dmax = 10, delta = 0.9; Figs. 6/7: eta = 0.0 / 0.5, b = b^equal,
              gamma panels 0.0, 0.5, 0.7, 1.0 (R1-Q1 adopts gamma in {0, 0.5, 1}).

b = equal (b_v = 1; normalisation n b / sum b leaves it 1).  Then per node w:
  Sb_w = sum_{v: 2 <= d(w,v) <= dmax} delta^(d(w,v)-1)
  Hb_w = sum_{u} sum_{v: 2 <= d(u,v) <= dmax} delta^(d-1)/(d-1) * sigma_uv(w)/sigma_uv   (w strict intermediary)
  SHCE_w = k_w + gamma Sb_w + (1-gamma) Hb_w - eta * ((2m + sum Sb) / 2m) * k_w.
Algorithm: level-synchronous BFS from batches of sources (dense batch x component arrays, sparse adjacency products),
geodesic counts sigma, then Brandes dependency accumulation with target weight w(u,v) = delta^(d-1)/(d-1):
  dep_u(x) = sum_{y: x in pred_u(y)} sigma_ux / sigma_uy (w(u,y) + dep_u(y)),  Hb_x = sum_u dep_u(x).
Exactly the native shce_geodesic_payoff quantities (scores = (A + gamma S + (1-gamma) H) b - eta cost_factor degree),
which enumerates every geodesic explicitly (bounded to 64 nodes; executed as the oracle).
Empty graph: 1^T A 1 = 0 makes the source cost normaliser undefined (native raises) -> domain failure.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _p4_pathfam_common as K  # noqa: E402

SOURCE_BATCH = 256        # sources per dense batch (memory bound only)
GROUP_TARGET = 4000       # small components are packed into groups of about this many nodes (block diagonal)

GH20_PRIMARY = {"delta": 0.9, "dmax": 10, "b": "equal"}
GH20_PRIMARY_ETA = (0.0, 0.5)
GH20_PRIMARY_GAMMA = (0.0, 0.5, 1.0)
GH20_LOCATORS = ("PDF pp. 10-13 (beta_w, s_wv, h_wv, Eq. (3), b normalisation, SHCE display, Table 1); "
                 "PDF pp. 18-19 (dmax = 10, delta = 0.9, Figs. 6-7: eta = 0.0 / 0.5, b = b^equal)")
# registry dmax = 2 scenario grid (shce_two_step.py SCENARIO_PROTOCOL; 2016 assignee pilot), sensitivity lane only
DMAX2_GRID = {"dmax": 2, "b": "equal", "delta": (0.25, 0.5, 0.75), "gamma": (0.0, 0.25, 0.5, 0.75, 1.0),
              "eta": (0.0, 0.5, 1.0)}


def parameter_set(delta: float, dmax: int, gamma: float, eta: float, role: str) -> dict:
    """The frozen PARAMETERS dict of ONE SHCE parameter set (one cell = one set; never combined)."""
    return {"formula_version": "GH20_SHCE_DISPLAYED_DERIVATION_DELTA_POW_L_MINUS_1",
            "delta": float(delta), "dmax": int(dmax), "b": "equal", "gamma": float(gamma), "eta": float(eta),
            "benefit_normalisation": "b <- n b / sum(b) (GH20 PDF p. 12); equal -> all ones",
            "cost_normaliser": "1^T (A+S) b / 1^T A 1 (GH20 PDF p. 13)",
            "tie_rule": "binary_edge_iff_shared_patent_count_ge_1", "role": role}


def primary_sets() -> list[dict]:
    return [parameter_set(GH20_PRIMARY["delta"], GH20_PRIMARY["dmax"], g, e, "PRIMARY_GH20_EMPIRICAL_R1Q1")
            for e in GH20_PRIMARY_ETA for g in GH20_PRIMARY_GAMMA]


def dmax2_sensitivity_sets() -> list[dict]:
    return [parameter_set(d, 2, g, e, "SENSITIVITY_REGISTRY_DMAX2_GRID_R1Q1")
            for d in DMAX2_GRID["delta"] for g in DMAX2_GRID["gamma"] for e in DMAX2_GRID["eta"]]


def _groups(graph: dict) -> list:
    """Component node lists packed into groups (components never split; each group block diagonal)."""
    _, labels, members = K.components(graph)
    groups, current, size = [], [], 0
    for nodes in sorted((m for m in members if m.size >= 3), key=lambda m: -m.size):
        if nodes.size >= GROUP_TARGET:
            groups.append([nodes])
            continue
        current.append(nodes)
        size += nodes.size
        if size >= GROUP_TARGET:
            groups.append(current)
            current, size = [], 0
    if current:
        groups.append(current)
    return groups


def _batch(Ag, sources, delta: float, dmax: int):
    """Sb for the sources and the dependency column sums (Hb contribution) of the batch.  Ag: group CSR (float64)."""
    import numpy as np

    c = Ag.shape[0]
    B = len(sources)
    rows = np.arange(B)
    dist = np.full((B, c), -1, dtype=np.int16)
    sigma = np.zeros((B, c), dtype=np.float64)
    dist[rows, sources] = 0
    sigma[rows, sources] = 1.0
    frontier = sigma.copy()
    maxd = 0
    for d in range(1, dmax + 1):
        nxt = np.asarray(Ag.T.dot(frontier.T)).T          # (frontier @ A); A symmetric
        new = (dist < 0) & (nxt > 0)
        if not new.any():
            break
        dist[new] = d
        sigma[new] = nxt[new]
        frontier = np.where(new, nxt, 0.0)
        maxd = d
    s_weight = np.zeros(dmax + 2)
    h_weight = np.zeros(dmax + 2)
    for d in range(2, dmax + 1):
        s_weight[d] = delta ** (d - 1)
        h_weight[d] = delta ** (d - 1) / (d - 1)
    idx = np.where(dist >= 0, dist, dmax + 1).astype(np.int64)
    sb = s_weight[idx].sum(axis=1)
    wt = h_weight[idx]
    dep = np.zeros((B, c), dtype=np.float64)
    for d in range(maxd, 1, -1):
        level = dist == d
        coef = np.where(level, (wt + dep) / np.where(level, sigma, 1.0), 0.0)
        contrib = np.asarray(Ag.dot(coef.T)).T             # sum over successors y of coef[y]
        prev = dist == d - 1
        dep += np.where(prev, sigma * contrib, 0.0)
    return sb, dep.sum(axis=0), dep


def shce_vectors(graph: dict, delta: float, dmax: int) -> dict:
    """{degree, Sb, Hb, cost_factor} for b = equal; cached per (graph, delta, dmax)."""
    cache = K._cache(graph)
    key = ("shce", float(delta), int(dmax))
    if key in cache:
        return cache[key]
    import numpy as np

    A = K.csr(graph)
    n = A.shape[0]
    k = np.diff(A.indptr).astype(np.float64)
    Sb = np.zeros(n)
    Hb = np.zeros(n)
    for group in _groups(graph):
        nodes = np.concatenate(group)
        Ag = A[nodes][:, nodes].tocsr()
        for s in range(0, nodes.size, SOURCE_BATCH):
            src = np.arange(s, min(nodes.size, s + SOURCE_BATCH))
            sb, hsum, _ = _batch(Ag, src, delta, dmax)
            Sb[nodes[src]] = sb
            Hb[nodes] += hsum
    two_m = float(k.sum())
    if two_m == 0.0:
        raise ValueError("SHCE_EMPTY_GRAPH_COST_NORMALISER_UNDEFINED")
    out = {"degree": k, "Sb": Sb, "Hb": Hb, "cost_factor": (two_m + math.fsum(Sb.tolist())) / two_m,
           "sum_Sb": math.fsum(Sb.tolist()), "sum_Hb": math.fsum(Hb.tolist())}
    cache[key] = out
    return out


def source_dependencies(graph: dict, source: int, delta: float, dmax: int):
    """(Sb_source, dep vector over all nodes) for ONE source (oracle access to the per-source accumulation)."""
    import numpy as np

    A = K.csr(graph)
    _, labels, members = K.components(graph)
    nodes = members[labels[source]]
    dep_full = np.zeros(A.shape[0])
    if nodes.size < 3:
        return 0.0, dep_full
    Ag = A[nodes][:, nodes].tocsr()
    local = int(np.searchsorted(nodes, source))
    sb, _, dep = _batch(Ag, np.array([local]), delta, dmax)
    dep_full[nodes] = dep[0]
    return float(sb[0]), dep_full


def shce_rows(graph: dict, ego_indices, params: dict) -> list[dict]:
    v = shce_vectors(graph, params["delta"], params["dmax"])
    g, e = params["gamma"], params["eta"]
    ids = graph["node_ids"]
    rows = []
    for i in ego_indices:
        k = float(v["degree"][i])
        score = k + g * float(v["Sb"][i]) + (1.0 - g) * float(v["Hb"][i]) - e * v["cost_factor"] * k
        rows.append({"node_id": ids[i], "degree": int(k), "Sb": float(v["Sb"][i]), "Hb": float(v["Hb"][i]),
                     "cost_factor": float(v["cost_factor"]), "SHCE": float(score)})
    return rows


OUTPUT_COLUMNS = ["node_id", "degree", "Sb", "Hb", "cost_factor", "SHCE"]


def nx_source_reference(graph: dict, source: int, delta: float, dmax: int) -> tuple[float, dict]:
    """Independent reference for one source by explicit geodesic enumeration (networkx all_shortest_paths), as the
    native shce_two_step.independent_geodesic / shce_geodesic do: (Sb_source, {w: dependency})."""
    import networkx as nx

    _, labels, members = K.components(graph)
    nodes = [int(x) for x in members[labels[source]]]
    adjacency = graph["adjacency"]
    G = nx.Graph()
    G.add_nodes_from(nodes)
    for v in nodes:
        for x in adjacency[v]:
            if v < x:
                G.add_edge(v, x)
    dist = nx.single_source_shortest_path_length(G, source, cutoff=dmax)
    sb = 0.0
    dep: dict[int, float] = {}
    for t, d in dist.items():
        if d < 2:
            continue
        sb += delta ** (d - 1)
        paths = list(nx.all_shortest_paths(G, source, t))
        scale = delta ** (d - 1) / (d - 1) / len(paths)
        for path in paths:
            for w in path[1:-1]:
                dep[w] = dep.get(w, 0.0) + scale
    return sb, dep


def geodesic_path_budget(graph: dict, source: int, dmax: int, cap: int) -> bool:
    """True when the number of geodesics from `source` (to targets within dmax) is at most `cap` (oracle cost)."""
    import numpy as np

    A = K.csr(graph)
    _, labels, members = K.components(graph)
    nodes = members[labels[source]]
    if nodes.size < 3:
        return True
    Ag = A[nodes][:, nodes].tocsr()
    local = int(np.searchsorted(nodes, source))
    dist = np.full(nodes.size, -1)
    sigma = np.zeros(nodes.size)
    dist[local], sigma[local] = 0, 1.0
    frontier = sigma.copy()
    total = 0.0
    for d in range(1, dmax + 1):
        nxt = Ag.dot(frontier)
        new = (dist < 0) & (nxt > 0)
        if not new.any():
            break
        dist[new], sigma[new] = d, nxt[new]
        frontier = np.where(new, nxt, 0.0)
        if d >= 2:
            total += float(sigma[new].sum()) * d
        if total > cap:
            return False
    return True
