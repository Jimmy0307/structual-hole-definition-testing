"""Exact native ego-gap walk-discounted quality from BCON26 Appendix B.

Formula: r_jk = [A_{-i}^2 (I - beta A_{-i})^-1]_{jk};
q_jk = 1 / (1 + r_jk). The caller must provide beta satisfying
0 < beta < 1/lambda_max(A_{-i}). Input is a simple binary undirected graph.
This exact solver is intended for method validation and bounded use; it does
not silently truncate the walk series.
"""
from __future__ import annotations

from itertools import combinations
from typing import Hashable

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import eigsh, splu


def _binary_adjacency(adjacency):
    a = sparse.csr_matrix(adjacency, dtype=float)
    if a.ndim != 2 or a.shape[0] != a.shape[1]:
        raise ValueError("adjacency must be square")
    a.sum_duplicates()
    a.eliminate_zeros()
    if np.any(a.data != 1.0):
        raise ValueError("source formula requires binary ties")
    if np.any(a.diagonal() != 0):
        raise ValueError("self-loops are outside the source input contract")
    delta = (a - a.T).tocsr()
    delta.eliminate_zeros()
    if delta.nnz:
        raise ValueError("source formula requires an undirected graph")
    return a


def _largest_eigenvalue(a):
    n = a.shape[0]
    if n == 0 or a.nnz == 0:
        return 0.0
    if n <= 3:
        return max(0.0, float(np.linalg.eigvalsh(a.toarray())[-1]))
    return max(0.0, float(eigsh(a, k=1, which="LA", return_eigenvectors=False)[0]))


def walk_discounted_open_gap_quality(adjacency, ego: int, beta: float,
                                     labels: list[Hashable] | None = None,
                                     max_nodes: int = 5000,
                                     rhs_batch_size: int = 32) -> dict:
    """Return exact q_jk for ego's open alter pairs and their sum.

    A resolvent factorization is performed on the ego-deleted graph. The
    spectral-radius restriction is checked per ego-deleted graph, as required
    by the source. Dense right-hand sides are bounded by rhs_batch_size.
    """
    a = _binary_adjacency(adjacency)
    n = a.shape[0]
    if n > max_nodes:
        raise ResourceWarning(f"ego-deleted graph has {n} nodes; max_nodes={max_nodes}")
    if not isinstance(ego, (int, np.integer)) or not 0 <= int(ego) < n:
        raise IndexError("ego index is outside adjacency")
    if not np.isfinite(beta) or beta <= 0:
        raise ValueError("beta must be finite and positive")
    if rhs_batch_size < 1:
        raise ValueError("rhs_batch_size must be positive")
    if labels is not None and len(labels) != n:
        raise ValueError("labels length must equal graph order")

    keep = np.arange(n) != int(ego)
    reduced = a[keep][:, keep].tocsr()
    original_nodes = np.flatnonzero(keep)
    rho = _largest_eigenvalue(reduced)
    if rho > 0 and not beta * rho < 1.0:
        raise ValueError(f"beta must satisfy beta < 1/lambda_max; beta*lambda_max={beta*rho:.16g}")

    ego_neighbors = a.indices[a.indptr[int(ego)]:a.indptr[int(ego) + 1]]
    pos = {int(v): i for i, v in enumerate(original_nodes)}
    alters = [int(v) for v in ego_neighbors]
    gaps = [(u, v) for u, v in combinations(alters, 2) if a[u, v] == 0]
    if not gaps:
        return {"ego": int(ego), "beta": float(beta), "spectral_radius": rho,
                "open_gap_count": 0, "walk_redundancy": {}, "pair_quality": {},
                "walk_discounted_quality": 0.0,
                "zero_spectral_radius_convention": rho == 0.0}

    a2 = (reduced @ reduced).tocsr()
    system = (sparse.eye(reduced.shape[0], format="csc") -
              beta * reduced.tocsc())
    factor = splu(system)
    target_ids = sorted({v for pair in gaps for v in pair})
    solved = {}
    for start in range(0, len(target_ids), rhs_batch_size):
        block = target_ids[start:start + rhs_batch_size]
        local_cols = np.asarray([pos[v] for v in block], dtype=np.int64)
        rhs = a2[:, local_cols].toarray()
        values = factor.solve(rhs)
        solved.update({v: values[:, j] for j, v in enumerate(block)})

    redundancy, quality = {}, {}
    for u, v in gaps:
        # For symmetric A, A^2 and (I-beta*A)^-1 commute.
        r = float(solved[v][pos[u]])
        if r < -1e-10:
            raise ArithmeticError(f"negative walk redundancy from nonnegative graph: {r}")
        r = max(0.0, r)
        key = (labels[u], labels[v]) if labels is not None else (u, v)
        redundancy[key] = r
        quality[key] = 1.0 / (1.0 + r)
    return {"ego": labels[ego] if labels is not None else int(ego),
            "beta": float(beta), "spectral_radius": rho,
            "open_gap_count": len(gaps), "walk_redundancy": redundancy,
            "pair_quality": quality,
            "walk_discounted_quality": float(sum(quality.values())),
            "zero_spectral_radius_convention": rho == 0.0,
            "solver": "sparse LU exact resolvent; no series truncation"}

