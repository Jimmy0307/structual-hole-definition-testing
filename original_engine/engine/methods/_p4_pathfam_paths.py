"""P4 lane "pathfam" computational kernels (NOT a plugin; no METHOD_ID).

shortest-bypass (BCON26 App. B, PDF pp. 25-26; R1-Q4):
    for ego i and each brokered pair {a, b} (a, b in N(i), a !~ b): d_ab = shortest-path length between a and b in
    G - i (whole window graph with ego deleted); q_ab = 1 - rho^(d_ab - 1), q_ab = 1 if no bypass exists.
    Exact algorithm (formula unchanged): d_ab = 2  <=>  a and b have a common neighbour other than ego, i.e. the
    whole-network common-neighbour count c_ab >= 2 (ego is always one); pairs with c_ab = 1 get d_ab >= 3 or
    infinity from an unweighted scipy.csgraph BFS on the ego's connected component with ego removed.
    Aggregation as native bypass_exclusivity.score and BCON26 Sec. 5.2 (PDF p. 19): PQ = sum_q, Q = PQ / P
    (undefined at P = 0).

walk-discounted (BCON26 App. B, PDF pp. 26-27; R1-Q3):
    r_ab(beta) = sum_{m>=2} beta^(m-2) (A_{-i}^m)_ab = [A_{-i}^2 (I - beta A_{-i})^-1]_ab,  q_ab = 1 / (1 + r_ab).
    beta = 0.5 / rho(A_full) per network x window (R1-Q3).  Exact algebra (formula unchanged):
      for a != b non-adjacent, A_{-i}^2 (I - beta A_{-i})^-1 = ((I - beta A_{-i})^-1 - I - beta A_{-i}) / beta^2, so
      r_ab = [(I - beta A_{-i})^-1]_ab / beta^2; and with W = (I - beta A_C)^-1 on ego's component C (block
      diagonal over components), the principal-submatrix inverse is
      [(I - beta A_{-i})^-1]_ab = W_ab - W_ai W_ib / W_ii.
    One factorisation per component replaces one factorisation per ego (the native walk_discounted_open_gap_quality
    factorises the ego-deleted graph per ego; it is executed as the oracle).  Convergence: beta * rho(A_{-i}) <=
    beta * rho(A_C) (Cauchy interlacing; principal submatrix of a symmetric matrix) is checked per ego before
    computing, with rho(A_C) + its numerical error bound.
"""
from __future__ import annotations

import json
import math
import sys
from itertools import combinations
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _p4_pathfam_common as K  # noqa: E402

BLOCK_CELLS = 4_000_000          # dense k x k common-neighbour blocks (memory bound only)
BFS_SOURCE_BATCH = 256           # sources per csgraph call (memory bound only)
DENSE_COMPONENT_MAX = 2000       # dense LAPACK inverse / eigvalsh up to this component size, sparse above
SOLVE_BLOCK = 512                # right-hand sides per sparse LU solve block
NEG_R_TOL = 1e-10                # native: r < -1e-10 raises ArithmeticError, else r = max(0, r)


# ===================================================================================================== bypass

def bypass_histogram(graph: dict, i: int) -> dict:
    """{distance (int) or None: count} over ego i's brokered pairs (exact; see module docstring)."""
    import numpy as np
    from scipy.sparse import csgraph

    A = K.csr(graph)
    N = A.indices[A.indptr[i]:A.indptr[i + 1]]
    k = int(N.size)
    hist: dict = {}
    if k < 2:
        return hist
    rows = A[N].tocsr()
    sub = rows[:, N].tocsr()
    rest_src: list[int] = []
    rest_dst: list[int] = []
    d2 = 0
    step = max(1, min(k, BLOCK_CELLS // max(1, k)))
    for s in range(0, k, step):
        e = min(k, s + step)
        common = (rows[s:e] @ rows.T).toarray()
        adj = sub[s:e].toarray()
        for r in range(e - s):
            a = s + r
            cols = np.arange(a + 1, k)
            gap = cols[adj[r, a + 1:] == 0]
            if not gap.size:
                continue
            c = common[r, gap]
            if c.size and c.min() < 1:
                raise ValueError("BYPASS_COMMON_NEIGHBOUR_BELOW_ONE")
            d2 += int((c >= 2).sum())
            far = gap[c == 1]
            if far.size:
                rest_src.extend([a] * int(far.size))
                rest_dst.extend(far.tolist())
    if d2:
        hist[2] = d2
    if rest_src:
        _, labels, members = K.components(graph)
        comp = members[labels[i]]
        keep = comp[comp != i]
        local = {int(v): t for t, v in enumerate(keep.tolist())}
        Ac = A[keep][:, keep].tocsr()
        src_alters = sorted(set(rest_src))
        by_src: dict[int, list[int]] = {}
        for a, b in zip(rest_src, rest_dst):
            by_src.setdefault(a, []).append(b)
        for s0 in range(0, len(src_alters), BFS_SOURCE_BATCH):
            batch = src_alters[s0:s0 + BFS_SOURCE_BATCH]
            dist = csgraph.shortest_path(Ac, method="D", directed=False, unweighted=True,
                                         indices=[local[int(N[a])] for a in batch])
            for row, a in enumerate(batch):
                for b in by_src[a]:
                    d = dist[row, local[int(N[b])]]
                    if math.isinf(d):
                        key = None
                    else:
                        key = int(round(d))
                        if key < 3:
                            raise ValueError("BYPASS_DISTANCE_BELOW_THREE_FOR_UNSHARED_PAIR")
                    hist[key] = hist.get(key, 0) + 1
    return hist


def bypass_value(hist: dict, rho: float) -> float:
    """native bypass_exclusivity.score: sum(n*(1-rho**(d-1) if d is not None else 1) for d, n in hist.items()),
    iterated in canonical order (finite distances ascending, None last).  For rho = 0.5 every term is an exact
    binary fraction, so the sum is order-independent and bit-identical to the native."""
    items = sorted(((d, n) for d, n in hist.items() if d is not None)) + ([(None, hist[None])] if None in hist else [])
    return float(sum(n * (1 - rho ** (d - 1) if d is not None else 1) for d, n in items))


def hist_json(hist: dict) -> str:
    return json.dumps({("inf" if d is None else str(d)): int(n) for d, n in hist.items()}, sort_keys=True,
                      separators=(",", ":"))


def bypass_row(graph: dict, i: int, rho: float) -> dict:
    hist = bypass_histogram(graph, i)
    P = int(sum(hist.values()))
    value = bypass_value(hist, rho)
    disconnected = int(hist.get(None, 0))
    return {"node_id": graph["node_ids"][i], "degree": graph["degree"][i], "P": P,
            "bypass_reachable_pairs": P - disconnected, "bypass_disconnected_pairs": disconnected,
            "bypass_distance_histogram": hist_json(hist), "PQ_bypass": value,
            "Q_bypass": (value / P) if P else None,
            "undefined_reason": None if P else "P_ZERO_NO_BROKERED_PAIRS"}


# ===================================================================================================== spectra

def component_spectrum(Ac) -> dict:
    """Largest eigenvalue of a connected component's binary adjacency (= its spectral radius, Perron-Frobenius) with
    an a-posteriori error bound: residual ||A x - lam x||_2 / ||x||_2 (symmetric A: an eigenvalue lies within it) plus
    the LAPACK/ARPACK backward-error term c * n * eps * ||A||_1."""
    import numpy as np

    c = Ac.shape[0]
    if c <= 1 or Ac.nnz == 0:
        return {"rho": 0.0, "error_bound": 0.0, "method": "EMPTY_ZERO", "size": int(c)}
    if c == 2:
        return {"rho": 1.0, "error_bound": 0.0, "method": "K2_EXACT", "size": 2}
    norm1 = float(np.abs(Ac).sum(axis=0).max())
    if c <= DENSE_COMPONENT_MAX:
        dense = Ac.toarray()
        values, vectors = np.linalg.eigh(dense)
        lam, x = float(values[-1]), vectors[:, -1]
        method = "numpy.linalg.eigh (LAPACK syevd), dense"
    else:
        from scipy.sparse.linalg import eigsh

        values, vectors = eigsh(Ac, k=1, which="LA", v0=np.ones(c), tol=0)
        lam, x = float(values[0]), vectors[:, 0]
        method = "scipy.sparse.linalg.eigsh (ARPACK, which=LA, v0=ones, tol=0)"
    resid = float(np.linalg.norm(Ac @ x - lam * x) / np.linalg.norm(x))
    bound = resid + 4.0 * c * np.finfo(float).eps * norm1
    return {"rho": lam, "error_bound": bound, "method": method, "size": int(c), "residual": resid}


def window_spectrum(graph: dict) -> dict:
    """rho(A_full) = max over components; per-component (rho, error bound) for the per-ego convergence check."""
    cache = K._cache(graph)
    if "spectrum" not in cache:
        A = K.csr(graph)
        count, labels, members = K.components(graph)
        per = {}
        best = {"rho": 0.0, "error_bound": 0.0, "method": "EMPTY_ZERO", "size": 0}
        best_comp = None
        for cidx in range(count):
            nodes = members[cidx]
            if nodes.size < 2:
                continue
            spec = component_spectrum(A[nodes][:, nodes].tocsr()) if nodes.size > 2 else \
                {"rho": 1.0, "error_bound": 0.0, "method": "K2_EXACT", "size": 2}
            per[cidx] = spec
            if spec["rho"] > best["rho"]:
                best, best_comp = spec, cidx
        cache["spectrum"] = {"rho_full": best["rho"], "rho_full_error_bound": best["error_bound"],
                             "rho_full_method": best["method"], "rho_full_component_size": best["size"],
                             "rho_full_component": best_comp, "per_component": per,
                             "method": "per connected component: dense LAPACK eigh up to "
                                       f"{DENSE_COMPONENT_MAX} nodes, ARPACK eigsh above; rho(A_full) = max"}
    return cache["spectrum"]


# ===================================================================================================== walk

def walk_beta(graph: dict, c_factor: float) -> float | None:
    """beta = c / rho(A_full) (R1-Q3: c = 0.5); None when rho(A_full) = 0 (no edge: no division)."""
    rho = window_spectrum(graph)["rho_full"]
    return None if rho == 0.0 else c_factor / rho


def _component_w(Ac, beta: float, need_cols, pattern):
    """W restricted to `pattern` (CSC, same shape) for W = (I - beta A_C)^-1.  Dense inverse for small components,
    sparse LU (MMD_AT_PLUS_A ordering) + blocked solves otherwise."""
    import numpy as np
    from scipy import sparse
    from scipy.sparse.linalg import splu

    c = Ac.shape[0]
    M = (sparse.identity(c, format="csc") - beta * Ac.tocsc()).tocsc()
    if c <= DENSE_COMPONENT_MAX:
        return ("dense", np.linalg.solve(M.toarray(), np.eye(c)))
    lu = splu(M, permc_spec="MMD_AT_PLUS_A")
    P = pattern.tocsc()
    P.sort_indices()
    data = np.zeros(P.nnz, dtype=np.float64)
    cols = np.asarray(sorted(need_cols), dtype=np.int64)
    for s in range(0, cols.size, SOLVE_BLOCK):
        block = cols[s:s + SOLVE_BLOCK]
        rhs = np.zeros((c, block.size))
        rhs[block, np.arange(block.size)] = 1.0
        X = lu.solve(rhs)
        for t, u in enumerate(block.tolist()):
            lo, hi = P.indptr[u], P.indptr[u + 1]
            data[lo:hi] = X[P.indices[lo:hi], t]
    W = sparse.csc_matrix((data, P.indices.copy(), P.indptr.copy()), shape=(c, c))
    return ("sparse", W)


def walk_prepare(graph: dict, c_factor: float) -> dict:
    """Per window: beta, spectrum and, per component holding an ego with P >= 1, the needed W entries."""
    cache = K._cache(graph)
    key = ("walk", c_factor)
    if key in cache:
        return cache[key]
    import numpy as np
    from scipy import sparse

    spectrum = window_spectrum(graph)
    beta = walk_beta(graph, c_factor)
    A = K.csr(graph)
    count, labels, members = K.components(graph)
    comp_w: dict[int, Any] = {}
    if beta is not None:
        for cidx in range(count):
            nodes = members[cidx]
            if nodes.size < 3:
                continue
            egos = [int(v) for v in nodes if K.gap_count(graph, int(v)) > 0]
            if not egos:
                continue
            Ac = A[nodes][:, nodes].tocsr()
            local = {int(v): t for t, v in enumerate(nodes.tolist())}
            need = set()
            for v in egos:
                need.add(local[v])
                need.update(local[int(x)] for x in graph["adjacency"][v])
            pattern = None
            if nodes.size > DENSE_COMPONENT_MAX:
                pattern = ((Ac @ Ac) + Ac + sparse.identity(nodes.size, format="csr")).tocsc()
                pattern.data[:] = 1.0
            comp_w[cidx] = (local, _component_w(Ac, beta, need, pattern))
    out = {"beta": beta, "spectrum": spectrum, "components": comp_w, "c_factor": c_factor}
    cache[key] = out
    return out


def walk_row(graph: dict, i: int, c_factor: float) -> dict:
    """One output row (exact algebra of the module docstring; native gap order and accumulation)."""
    import numpy as np

    prep = walk_prepare(graph, c_factor)
    beta, spectrum = prep["beta"], prep["spectrum"]
    adjacency = graph["adjacency"]
    alters = list(adjacency[i])
    g = K.set_graph(graph)
    gaps = [(u, v) for u, v in combinations(alters, 2) if v not in g[u]]
    _, labels, _ = K.components(graph)
    cidx = int(labels[i])
    comp_spec = spectrum["per_component"].get(cidx, {"rho": 0.0, "error_bound": 0.0})
    bound = None if beta is None else beta * (comp_spec["rho"] + comp_spec["error_bound"])
    base = {"node_id": graph["node_ids"][i], "degree": graph["degree"][i], "P": len(gaps), "beta": beta,
            "rho_full": spectrum["rho_full"], "beta_rho_minus_ego_upper_bound": bound}
    if not gaps:
        return {**base, "PQ_walk": 0.0, "Q_walk": None, "undefined_reason": "P_ZERO_NO_BROKERED_PAIRS"}
    if bound is None or not bound < 1.0:
        raise ValueError(f"WALK_CONVERGENCE_CHECK_FAILED:ego={i}:beta*rho_upper={bound}")
    local, (kind, W) = prep["components"][cidx]
    S = [local[i]] + [local[a] for a in alters]
    sub = W[np.ix_(S, S)] if kind == "dense" else W[S][:, S].toarray()
    pos = {a: t + 1 for t, a in enumerate(alters)}
    wii = sub[0, 0]
    beta2 = beta * beta
    quality = []
    for u, v in gaps:
        pu, pv = pos[u], pos[v]
        r = (sub[pu, pv] - sub[pu, 0] * sub[0, pv] / wii) / beta2
        if r < -NEG_R_TOL:
            raise ArithmeticError(f"negative walk redundancy from nonnegative graph: {r}")
        r = max(0.0, float(r))
        quality.append(1.0 / (1.0 + r))
    pq = float(sum(quality))
    return {**base, "PQ_walk": pq, "Q_walk": pq / len(gaps), "undefined_reason": None}
