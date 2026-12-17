"""Step 3b: measures that need the whole network: HIS, MaxD, SHCE, bypass Q and walk Q."""
from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.sparse import csgraph

from . import config as cfg
from .networks import Network


def communities(a: sp.csr_matrix) -> np.ndarray:
    """Louvain groups, numbered by their smallest member. Our choice, not the definition of Lou & Tang (2013)."""
    g = nx.Graph()
    g.add_nodes_from(range(a.shape[0]))
    up = sp.triu(a, 1).tocsr()
    up.sort_indices()
    g.add_edges_from((i, int(j)) for i in range(a.shape[0]) for j in up.indices[up.indptr[i]:up.indptr[i + 1]])
    groups = nx.community.louvain_communities(g, weight=None, resolution=cfg.LOUVAIN_RESOLUTION, seed=cfg.LOUVAIN_SEED)
    label = np.empty(a.shape[0], np.int32)
    for number, members in enumerate(sorted((sorted(c) for c in groups), key=lambda c: c[0])):
        label[members] = number
    return label


def pagerank(a: sp.csr_matrix, tolerance: float = 1e-13, limit: int = 10_000) -> np.ndarray:
    n, deg = a.shape[0], np.diff(a.indptr)
    step = sp.diags(np.divide(1.0, deg, out=np.zeros(n), where=deg > 0)) @ a
    r = np.full(n, 1 / n)
    for _ in range(limit):
        new = (1 - cfg.PAGERANK_DAMPING) / n + cfg.PAGERANK_DAMPING * (step.T @ r + r[deg == 0].sum() / n)
        if np.abs(new - r).max() <= tolerance:
            return new
        r = new
    raise RuntimeError("PageRank did not converge")


def _spanner_terms(importance: np.ndarray) -> np.ndarray:
    """Best beta_|S| * min(importance in S) over community sets S of size >= 2 that contain each column."""
    beta = 0.5 - 0.5 ** np.arange(1, importance.shape[1] + 1)
    beta[0] = 0
    order = np.argsort(-importance, axis=1, kind="stable")
    ranked = np.take_along_axis(importance, order, 1) * beta
    best = np.maximum.accumulate(ranked[:, ::-1], axis=1)[:, ::-1]
    out = np.empty_like(importance)
    np.put_along_axis(out, order, best, 1)
    return out


def his(a: sp.csr_matrix, label: np.ndarray, tolerance: float = 1e-12, limit: int = 10_000) -> np.ndarray:
    """HIS score (Lou & Tang 2013, Eqs. 2-4). Components holding one community score 0 by definition."""
    authority, score = pagerank(a), np.zeros(a.shape[0])
    _, component = csgraph.connected_components(a, directed=False)
    for members in pd.Series(np.arange(len(component))).groupby(component).indices.values():
        groups, local = np.unique(label[members], return_inverse=True)
        if len(groups) < 2:
            continue
        sub = a[members][:, members].tocsr()
        value = np.where(local[:, None] == np.arange(len(groups)), authority[members][:, None], 0.0)
        for _ in range(limit):
            send = cfg.HIS_ALPHA * value + _spanner_terms(value)
            received = np.maximum.reduceat(send[sub.indices], sub.indptr[:-1], axis=0)
            new = np.maximum(value, received)
            change, value = (new - value).max(), new
            if change <= tolerance:
                break
        else:
            raise RuntimeError("HIS did not converge")
        score[members] = _spanner_terms(value).max(1)
    return score


def maxd(a: sp.csr_matrix, label: np.ndarray) -> np.ndarray:
    """Cross-community ties lost when one node is deleted (Lou & Tang 2013, Eq. 7, one-node case)."""
    edge = a.tocoo()
    return np.bincount(edge.row[label[edge.row] != label[edge.col]], minlength=a.shape[0])


def shce_parts(a: sp.csr_matrix) -> np.ndarray:
    """Indirect benefit and brokerage benefit of SHCE in one component (Ghaffar & Hurley 2020, pp. 10-13), equal weights."""
    m, n = a.toarray(), a.shape[0]
    dist, paths = np.full((n, n), -1), np.eye(n)
    np.fill_diagonal(dist, 0)
    front, levels = np.eye(n), 0
    for d in range(1, cfg.SHCE_DMAX + 1):
        reach = front @ m
        new = (dist < 0) & (reach > 0)
        if not new.any():
            break
        dist[new], paths[new], levels = d, reach[new], d
        front = np.where(new, reach, 0)
    far = dist >= 2
    benefit = np.where(far, cfg.SHCE_DELTA ** (np.maximum(dist, 1) - 1.0), 0)
    target = np.where(far, benefit / np.maximum(dist - 1, 1), 0)
    passed = np.zeros((n, n))
    for d in range(levels, 1, -1):
        here = dist == d
        back = np.where(here, (target + passed) / np.where(here, paths, 1), 0) @ m
        passed += np.where(dist == d - 1, paths * back, 0)
    return np.column_stack([benefit.sum(1), passed.sum(0)])


def shce(a: sp.csr_matrix, parts: np.ndarray) -> pd.DataFrame:
    """SHCE for the six published settings: eta 0 or 0.5, gamma 0, 0.5 or 1."""
    reach, broker = parts.T
    k = np.diff(a.indptr)
    factor = (k.sum() + reach.sum()) / k.sum()
    return pd.DataFrame({f"SHCE_eta{eta}_gamma{gamma}": k + gamma * reach + (1 - gamma) * broker - eta * factor * k
                         for eta in (0, 0.5) for gamma in (0, 0.5, 1)})


def substitute_quality(a: sp.csr_matrix, beta: float) -> np.ndarray:
    """Q in one component when detours count (Borgatti & Everett 2026, Appendix B): shortest detour and all discounted walks."""
    m, n = a.toarray(), a.shape[0]
    shared = m @ m
    w = np.linalg.inv(np.eye(n) - beta * m)
    out = np.full((n, 2), np.nan)
    for i in range(n):
        nb = np.flatnonzero(m[i])
        x, y = np.nonzero(np.triu(m[np.ix_(nb, nb)] == 0, 1))
        if not len(x):
            continue
        x, y = nb[x], nb[y]
        walks = (w[x, y] - w[x, i] * w[i, y] / w[i, i]) / beta ** 2
        quality = np.full(len(x), 1 - cfg.BYPASS_RHO)
        lone = np.flatnonzero(shared[x, y] == 1)
        if len(lone):
            rest = np.delete(np.arange(n), i)
            place = np.empty(n, int)
            place[rest] = np.arange(n - 1)
            source, where = np.unique(x[lone], return_inverse=True)
            length = csgraph.shortest_path(a[rest][:, rest], unweighted=True, indices=place[source])[where, place[y[lone]]]
            quality[lone] = np.where(np.isinf(length), 1, 1 - cfg.BYPASS_RHO ** (np.where(np.isinf(length), 1, length) - 1))
        out[i] = quality.mean(), (1 / (1 + walks)).mean()
    return out


def blocks(a: sp.csr_matrix) -> list[np.ndarray]:
    """Members of every connected component that has at least one tie."""
    _, component = csgraph.connected_components(a, directed=False)
    return [m for m in pd.Series(np.arange(len(component))).groupby(component).indices.values() if len(m) > 1]


def dense_table(a: sp.csr_matrix) -> pd.DataFrame:
    """SHCE, Q_bypass and Q_walk, solved one component at a time (nothing can cross between components)."""
    parts, quality = np.zeros((a.shape[0], 2)), np.full((a.shape[0], 2), np.nan)
    members = blocks(a)
    radius = max(np.linalg.eigvalsh(a[m][:, m].toarray())[-1] for m in members)
    for m in members:
        sub = a[m][:, m].tocsr()
        sub.sort_indices()
        parts[m] = shce_parts(sub)
        quality[m] = substitute_quality(sub, cfg.WALK_BETA_SHARE / radius)
    return pd.concat([shce(a, parts), pd.DataFrame(quality, columns=["Q_bypass", "Q_walk"])], axis=1)


def global_table(net: Network) -> pd.DataFrame:
    """Community measures for any network; the dense ones only when the largest component fits in memory."""
    label = communities(net.adj)
    table = pd.DataFrame({"node_id": net.ids, "community": label, "HIS": his(net.adj, label), "MaxD": maxd(net.adj, label)})
    if max(map(len, blocks(net.adj))) <= cfg.DENSE_LIMIT:
        table = pd.concat([table, dense_table(net.adj)], axis=1)
    return table
