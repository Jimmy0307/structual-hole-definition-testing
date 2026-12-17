"""P4 lane descbetw: Brandes-Pich pivot-sampled shortest-path betweenness kernel (NOT a plugin; no METHOD_ID).

Researcher decision R2-Q3 (2026-12-09): global_betweenness_approximate is a SEPARATE method id from the exact Freeman/
Brandes betweenness; k = min(1000, n) pivots, seed = 42, canonical node order, NetworkX version recorded, binary
graphs only (unweighted shortest paths), pivot ids + sample hash + coverage recorded.

Estimator = NetworkX 3.6.1 betweenness_centrality(G, k, normalized, weight=None, endpoints=False, seed=42) exactly:
  pivots  = random.Random(42).sample(list(G.nodes()), k) with G.nodes() = node indices 0..n-1 (canonical order =
            harness node order = rank of the sorted node_id); k == n -> all nodes (NetworkX sets k = None: exact);
  D(v)    = sum_{s in pivots, s != v} delta_s(v),  delta_s(v) = sum_t sigma_st(v)/sigma_st (Brandes 2001 dependency);
  rescale (_rescale, endpoints=False, N = n - 1; no rescale if N < 2):
      exact (k = n):  raw = D/2 (Freeman C_B),  normalized = D / ((n-1)(n-2))  (= 2 C_B / (n^2 - 3n + 2));
      sampled k < n:  v not a pivot: raw = N D/(2k), normalized = D/(k (N-1));
                      v a pivot:     raw = N D/(2(k-1)), normalized = D/((k-1)(N-1)).
  NetworkX >= 3.x conditions the scale on whether v is a pivot; the classic Brandes & Pich (2007) n/k extrapolation
  differs by (n-1)/n for non-pivots.  D (pivot_dependency_sum) is stored, so any scale is re-derivable.
Kernel: level-synchronous BFS by sparse products restricted to the pivot's connected component (scipy), sigma and
delta as float64 exactly like NetworkX (sigma dict of floats).  Native reference: closure_20261204/
native_freeman_betweenness.py (exact, dense) is used by the oracle when k = n and n is small.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from typing import Any

PIVOT_CAP = 1000
SEED = 42
NX_VERSION_FROZEN = "3.6.1"
REL_TOL = 1e-9
FULL_SPMV_FRACTION = 0.25


def canonical_pivots(n: int, k_cap: int = PIVOT_CAP, seed: int = SEED) -> tuple[list[int], bool]:
    """(pivots in sample order, exact) -- NetworkX: k == len(G) -> k = None (all nodes, exact)."""
    k = min(k_cap, n)
    if k == n:
        return list(range(n)), True
    return random.Random(seed).sample(list(range(n)), k), False


def sample_sha256(node_ids, pivots: list[int]) -> str:
    payload = json.dumps([node_ids[p] for p in pivots], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def scales(n: int, k: int, exact: bool) -> dict:
    """NetworkX 3.6.1 _rescale factors (endpoints=False, undirected)."""
    N = n - 1
    if N < 2:
        return {"raw_pivot": 1.0, "raw_other": 1.0, "norm_pivot": 1.0, "norm_other": 1.0, "rescaled": False}
    if exact:
        return {"raw_pivot": 0.5, "raw_other": 0.5, "norm_pivot": 1.0 / (N * (N - 1)),
                "norm_other": 1.0 / (N * (N - 1)), "rescaled": True}
    return {"raw_pivot": N / ((k - 1) * 2) if k > 1 else math.nan, "raw_other": N / (k * 2),
            "norm_pivot": 1.0 / ((k - 1) * (N - 1)) if k > 1 else math.nan, "norm_other": 1.0 / (k * (N - 1)),
            "rescaled": True}


def csr_matrix(adjacency):
    import numpy as np
    from scipy import sparse

    import _layer_sidecar_p3 as L

    indptr, flat = L.adjacency_csr(adjacency)
    n = len(adjacency)
    A = sparse.csr_matrix((np.ones(flat.size, dtype=np.float64), flat.astype(np.int32), indptr), shape=(n, n))
    return A


class Components:
    """Connected components and per-component sub-matrices (cached; the giant component reuses A itself)."""

    def __init__(self, A) -> None:
        import numpy as np
        from scipy.sparse import csgraph

        self.A = A
        self.n = A.shape[0]
        self.count, self.label = csgraph.connected_components(A, directed=False)
        self.size = np.bincount(self.label, minlength=self.count)
        self._sub: dict[int, Any] = {}

    def sub(self, comp: int):
        """(matrix, global index array or None) for component comp."""
        import numpy as np

        if self.size[comp] * 2 > self.n:
            return self.A, None
        if comp not in self._sub:
            idx = np.flatnonzero(self.label == comp)
            self._sub[comp] = (self.A[idx][:, idx].tocsr(), idx)
        return self._sub[comp]


def _neighbour_sum(M, nodes, values, arcs_total: int, indptr):
    """y = M @ x with x supported on `nodes` (M symmetric): frontier-row transpose product or one full product."""
    import numpy as np

    arcs = int((indptr[nodes + 1] - indptr[nodes]).sum())
    if arcs > FULL_SPMV_FRACTION * arcs_total:
        x = np.zeros(M.shape[0])
        x[nodes] = values
        return M @ x
    return M[nodes].T @ values


def single_source_dependency(M, s: int):
    """Brandes (2001) single-source dependency delta_s(.) on the symmetric binary CSR M (delta_s(s) = 0), by level-
    synchronous BFS: sigma(next) = A sigma(frontier); delta(v) += sigma(v) sum_{w child} (1 + delta(w))/sigma(w)."""
    import numpy as np

    m = M.shape[0]
    indptr = M.indptr
    arcs_total = int(indptr[-1])
    sigma = np.zeros(m)
    dist = np.full(m, -1, dtype=np.int32)
    sigma[s], dist[s] = 1.0, 0
    levels = [np.asarray([s], dtype=np.int64)]
    while True:
        F = levels[-1]
        y = _neighbour_sum(M, F, sigma[F], arcs_total, indptr)
        new = np.flatnonzero((y > 0) & (dist < 0))
        if new.size == 0:
            break
        dist[new] = len(levels)
        sigma[new] = y[new]
        levels.append(new)
    delta = np.zeros(m)
    for d in range(len(levels) - 1, 0, -1):
        W = levels[d]
        coef = (1.0 + delta[W]) / sigma[W]
        y = _neighbour_sum(M, W, coef, arcs_total, indptr)
        V = levels[d - 1]
        delta[V] += sigma[V] * y[V]
    delta[s] = 0.0
    return delta, len(levels)


def dependency_sum(A, pivots: list[int], comps: Components | None = None, *, progress=None) -> dict:
    """D(v) = sum over pivots of delta_s(v) (pivot's own term excluded), restricted to the pivot's component."""
    import numpy as np

    comps = comps or Components(A)
    n = A.shape[0]
    D = np.zeros(n)
    levels_max = 0
    for r, s in enumerate(pivots):
        comp = int(comps.label[s])
        if comps.size[comp] <= 2:                       # no interior node possible
            continue
        M, idx = comps.sub(comp)
        local = s if idx is None else int(np.searchsorted(idx, s))
        delta, levels = single_source_dependency(M, local)
        levels_max = max(levels_max, levels)
        if idx is None:
            D += delta
        else:
            D[idx] += delta
        if progress is not None:
            progress(r)
    return {"D": D, "components": comps, "levels_max": levels_max}


def estimate_columns(D, pivots: list[int], exact: bool, n: int):
    """(raw estimate, normalized estimate) arrays with the NetworkX 3.6.1 factors."""
    import numpy as np

    k = len(pivots)
    f = scales(n, k, exact)
    is_pivot = np.zeros(n, dtype=bool)
    is_pivot[pivots] = True
    raw = D * np.where(is_pivot, f["raw_pivot"], f["raw_other"])
    norm = D * np.where(is_pivot, f["norm_pivot"], f["norm_other"])
    return raw, norm, is_pivot, f


# ----------------------------------------------------------------------------------------------- oracle helpers

def independent_dependency(A, s: int, dist_row):
    """Independent single-source dependency: distances from scipy.sparse.csgraph (C BFS), sigma and delta by
    vectorised accumulation over the shortest-path DAG arcs u->v (dist[v] = dist[u] + 1), level by level."""
    import numpy as np

    n = A.shape[0]
    dist = np.where(np.isfinite(dist_row), dist_row, -1).astype(np.int64)
    src = np.repeat(np.arange(n), np.diff(A.indptr))
    dst = A.indices.astype(np.int64)
    keep = (dist[src] >= 0) & (dist[dst] == dist[src] + 1)
    u, v = src[keep], dst[keep]
    lev_u = dist[u]
    order = np.argsort(lev_u, kind="stable")
    u, v, lev_u = u[order], v[order], lev_u[order]
    bounds = np.searchsorted(lev_u, np.arange(int(dist.max()) + 2))
    sigma = np.zeros(n)
    sigma[s] = 1.0
    for d in range(len(bounds) - 1):
        a, b = bounds[d], bounds[d + 1]
        if a < b:
            sigma += np.bincount(v[a:b], weights=sigma[u[a:b]], minlength=n)
    delta = np.zeros(n)
    for d in range(len(bounds) - 2, -1, -1):
        a, b = bounds[d], bounds[d + 1]
        if a < b:
            delta += np.bincount(u[a:b], weights=sigma[u[a:b]] / sigma[v[a:b]] * (1.0 + delta[v[a:b]]), minlength=n)
    delta[s] = 0.0
    return delta


def distance_identity(A, pivots: list[int], batch: int = 32) -> float:
    """sum_{s in pivots} sum_{t reachable, t != s} (d(s,t) - 1): equals sum_v D(v) (Brandes dependency identity)."""
    import numpy as np
    from scipy.sparse import csgraph

    total = []
    for a in range(0, len(pivots), batch):
        dist = csgraph.shortest_path(A, directed=False, unweighted=True, indices=pivots[a:a + batch])
        finite = np.isfinite(dist) & (dist > 0)
        total.append(float((dist[finite] - 1.0).sum()))
    return math.fsum(total)
