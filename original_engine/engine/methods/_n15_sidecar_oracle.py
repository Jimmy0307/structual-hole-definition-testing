"""V3.4 CANDIDATE helper (NOT a plugin; no METHOD_ID): independent dense whole-graph references for the N-15
topology-only CPC_subclass extension of ISH_degree_weighted, RSH_binary_sociocentric and ego_betweenness (R12-B3 item 5).

Each reference re-derives the published formula from the binary adjacency matrix A of the window graph with numpy
(an implementation path disjoint from the plugins' native / port code), for EVERY ego.  Dense evaluation is only
admitted for small layers (n <= DENSE_MAX_NODES; CPC_subclass has <= ~670 nodes), so the oracle is a full census, not
a sample.  Formulas:
  ego_betweenness (Everett & Borgatti 2005, Sec. 3, PDF p. 3): S = N(i), M = A[S,S];
      EB(i) = sum_{a<b in S, M_ab = 0} 1 / (1 + (M M)_ab)        (ego-net geodesics: via ego + via shared alters)
  RSH_binary_sociocentric (Burt 2015 p. 154, binary z): Cn = A A (whole-network common neighbours);
      RSH(i) = 1/2 sum_{(b,a) ordered, b != a in S} (1 - A_ba) (deg_b - Cn_ba) / deg_b ;  RSH_norm = RSH / (k(k-1)/2)
  ISH_degree_weighted (Yu et al. 2017 Defs. 1-4, Eqs. (2)-(3), p. 320): W = A o (k_i + k_j), P = D_w^-1 W,
      C(i) = sum_{j in N(i)} (P_ij + (P P)_ij)^2
"""
from __future__ import annotations

import math
import random
from typing import Callable

DENSE_MAX_NODES = 2000
NX_MAX_EGOS = 12
NX_MAX_DEGREE = 120
SIDECAR_BASE_MAX_DEGREE = 120   # original per-ego native/NetworkX oracle: bounded-degree egos only
SIDECAR_BASE_MAX_EGOS = 40


def dense_adjacency(graph: dict):
    import numpy as np

    n = len(graph["adjacency"])
    if n > DENSE_MAX_NODES:
        raise ValueError(f"DENSE_ORACLE_TOO_LARGE:{n}")
    A = np.zeros((n, n), dtype=np.float64)
    for i, nbrs in enumerate(graph["adjacency"]):
        A[i, list(nbrs)] = 1.0
    if not (A == A.T).all() or A.diagonal().any():
        raise ValueError("DENSE_ORACLE_ADJACENCY_NOT_SIMPLE_SYMMETRIC")
    return A


def ego_betweenness_all(A) -> list[float]:
    import numpy as np

    out = []
    for i in range(A.shape[0]):
        S = np.flatnonzero(A[i])
        if len(S) < 2:
            out.append(0.0)
            continue
        M = A[np.ix_(S, S)]
        P = M @ M
        iu = np.triu_indices(len(S), 1)
        mask = M[iu] == 0
        out.append(float(math.fsum((1.0 / (1.0 + P[iu][mask])).tolist())))
    return out


def rsh_all(A) -> list[tuple[float, float | None]]:
    import numpy as np

    deg = A.sum(axis=1)
    Cn = A @ A
    out = []
    for i in range(A.shape[0]):
        S = np.flatnonzero(A[i])
        k = len(S)
        if k < 2:
            out.append((0.0, None))
            continue
        adj = A[np.ix_(S, S)]
        val = (1.0 - adj) * (deg[S][:, None] - Cn[np.ix_(S, S)]) / deg[S][:, None]
        np.fill_diagonal(val, 0.0)
        raw = float(math.fsum(val.ravel().tolist())) / 2.0
        out.append((raw, raw / (k * (k - 1) / 2)))
    return out


def ish_all(A) -> list[float | None]:
    import numpy as np

    deg = A.sum(axis=1)
    W = A * (deg[:, None] + deg[None, :])
    w = W.sum(axis=1)
    P = np.divide(W, w[:, None], out=np.zeros_like(W), where=w[:, None] > 0)
    Q = (P + P @ P) ** 2 * A
    return [None if deg[i] == 0 else float(math.fsum(Q[i].tolist())) for i in range(A.shape[0])]


def rel_err(observed, expected) -> float:
    if observed is None or expected is None:
        return 0.0 if observed is None and expected is None else float("inf")
    return abs(float(observed) - float(expected)) / max(1.0, abs(float(expected)))


def compare(graph: dict, rows: list[dict], expected: list, extract: Callable[[dict], tuple], tol: float) -> dict:
    position = {node: i for i, node in enumerate(graph["node_ids"])}
    worst, bad, checked = 0.0, 0, 0
    for row in rows:
        i = position[row["node_id"]]
        exp = expected[i] if isinstance(expected[i], tuple) else (expected[i],)
        obs = extract(row)
        for o, e in zip(obs, exp):
            err = rel_err(o, e)
            worst = max(worst, err)
            bad += err > tol
        checked += 1
    return {"dense_checked_egos": checked, "dense_max_rel_error": worst, "dense_failures": int(bad),
            "dense_coverage": "ALL_ROWS" if checked == len(graph["node_ids"]) else f"{checked}_OF_{len(graph['node_ids'])}"}


def nx_ish_subset(graph: dict, rows: list[dict], seed: int, tol: float) -> dict:
    """Weighted NetworkX constraint (weight = k_i + k_j) on a seeded subset of moderate-degree egos."""
    import networkx as nx

    adjacency, degree = graph["adjacency"], graph["degree"]
    position = {node: i for i, node in enumerate(graph["node_ids"])}
    cand = sorted(i for i, d in enumerate(degree) if 0 < d <= NX_MAX_DEGREE)
    egos = sorted(random.Random(seed).sample(cand, min(NX_MAX_EGOS, len(cand))))
    G = nx.Graph()
    for i in egos:
        for j in adjacency[i]:
            G.add_edge(i, j, weight=float(degree[i] + degree[j]))
            for q in adjacency[j]:
                G.add_edge(j, q, weight=float(degree[j] + degree[q]))
    by_index = {position[r["node_id"]]: r for r in rows}
    worst = 0.0
    for i in egos:
        worst = max(worst, rel_err(by_index[i]["ISH"], nx.constraint(G, nodes=[i], weight="weight")[i]))
    return {"networkx_checked": len(egos), "networkx_max_rel_error": worst, "networkx_failures": int(worst > tol)}


def base_subset_rows(graph: dict, rows: list[dict], seed: int) -> tuple[list[dict], dict]:
    """Rows handed to the ORIGINAL plugin oracle on sidecar graphs: every isolate plus a seeded sample of at most
    SIDECAR_BASE_MAX_EGOS non-isolate egos with degree <= SIDECAR_BASE_MAX_DEGREE.  The dense census checks every row."""
    position = {node: i for i, node in enumerate(graph["node_ids"])}
    degree = graph["degree"]
    isolates = [r for r in rows if degree[position[r["node_id"]]] == 0]
    cand = sorted((r for r in rows if 0 < degree[position[r["node_id"]]] <= SIDECAR_BASE_MAX_DEGREE), key=lambda r: position[r["node_id"]])
    chosen = random.Random(seed).sample(cand, min(SIDECAR_BASE_MAX_EGOS, len(cand)))
    chosen.sort(key=lambda r: position[r["node_id"]])
    return isolates + chosen, {"base_oracle_scope": f"SEEDED_{len(chosen)}_EGOS_DEGREE_LE_{SIDECAR_BASE_MAX_DEGREE}_PLUS_{len(isolates)}_ISOLATES",
                               "base_oracle_candidates": len(cand), "base_oracle_egos": len(chosen)}
