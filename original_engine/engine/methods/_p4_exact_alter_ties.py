"""P4 Lane B (2026-12-09) exact ties-among-alters counts for efficiency / redundancy (NOT a plugin; no METHOD_ID).

Used only by methods/efficiency.py and methods/redundancy.py.  No formula is touched: this module returns the same
integer t_i that _burt_eb20_common.ties_among_alters(adjacency, i) returns, computed in C instead of a Python loop.

Identity.  With N(i) the adjacency list of i (no repeated entries) and A the 0/1 matrix A[i, q] = [q in N(i)]:

    legacy  twice_i = sum_{j in N(i)} sum_{q in N(j)} [q in N(i)]
                    = sum_{q} A[i, q] * sum_{j} A[i, j] A[j, q]  =  sum_q ((A @ A) o A)[i, q]
    t_i = twice_i // 2

Every term is a non-negative integer; the product is an int32 sparse matrix product (each entry is a count <= max
degree < 2**31) and the row sums are accumulated in int64, so the result is the exact integer, not an approximation.
The identity needs only "no repeated entry within an adjacency list" (no symmetry assumption, self loops counted the
same way as the legacy loop).  Any adjacency the fast path cannot certify (non-tuple rows with repeated entries,
out-of-range or non-integer entries) is routed to the legacy Python loop, so semantics are unchanged for every input.

Memory: one int32 CSR of A (8 bytes per stored arc + indptr), cached for the lifetime of one immutable adjacency
tuple; the product is evaluated in row blocks whose predicted product size sum_i min(n, sum_{j in N(i)} k_j) stays
below PRODUCT_NNZ_BUDGET entries.
"""
from __future__ import annotations

from itertools import chain
from typing import Sequence

PRODUCT_NNZ_BUDGET = 6_000_000   # entries of one (A[block] @ A) block: <= ~6e6 * 8 B data+indices, ~48 MB
METHOD_NOTE = ("exact integer per-ego ties among alters: row sums of (A[block] @ A) o A[block], int32 sparse product, "
               "int64 accumulation; Python-loop fallback for uncertified adjacency")

_CACHE: dict = {"adjacency": None, "state": None}


def _build(adjacency: Sequence[Sequence[int]]):
    """(csr int32 0/1 with sorted unique indices, alter_work int64) or None when the fast path cannot be certified."""
    import numpy as np
    from scipy import sparse

    n = len(adjacency)
    try:
        lengths = np.fromiter((len(a) for a in adjacency), dtype=np.int64, count=n)
        indptr = np.zeros(n + 1, dtype=np.int64)
        np.cumsum(lengths, out=indptr[1:])
        nnz = int(indptr[-1])
        flat = np.fromiter(chain.from_iterable(adjacency), dtype=np.int64, count=nnz)
    except (TypeError, ValueError, OverflowError):
        return None
    if nnz and (int(flat.min()) < 0 or int(flat.max()) >= n):
        return None
    if n >= 2 ** 31 or nnz >= 2 ** 31:
        return None
    A = sparse.csr_matrix((np.ones(nnz, dtype=np.int32), flat.astype(np.int32), indptr), shape=(n, n))
    del flat
    A.sort_indices()
    if nnz > 1:  # repeated entry inside one adjacency list -> not certified (the legacy loop counts multiplicity)
        repeated = np.diff(A.indices) == 0          # position p compares entries p and p + 1
        row_starts = indptr[1:-1]
        repeated[row_starts[(row_starts >= 1) & (row_starts < nnz)] - 1] = False   # pairs that straddle two rows
        if bool(repeated.any()):
            return None
    degree = lengths
    alter_work = np.asarray(A @ degree, dtype=np.int64).ravel()  # sum_{j in N(i)} k_j  (exact int64)
    return A, alter_work


def _state(adjacency: Sequence[Sequence[int]]):
    """Cached only for an immutable tuple of tuples (then object identity implies identical content); the cache holds
    a strong reference, so the identity can never be recycled while cached."""
    if _CACHE["adjacency"] is adjacency:
        return _CACHE["state"]
    state = _build(adjacency)
    if type(adjacency) is tuple and all(type(a) is tuple for a in adjacency):
        _CACHE["adjacency"], _CACHE["state"] = adjacency, state
    return state


def clear_cache() -> None:
    _CACHE["adjacency"] = _CACHE["state"] = None


def _blocks(egos, alter_work, n: int):
    import numpy as np

    pred = np.minimum(alter_work[egos], n)
    start, acc = 0, 0
    for pos, p in enumerate(pred.tolist()):
        if pos > start and acc + p > PRODUCT_NNZ_BUDGET:
            yield egos[start:pos]
            start, acc = pos, 0
        acc += p
    if start < len(egos):
        yield egos[start:]


def ties_among_alters_many(adjacency: Sequence[Sequence[int]], egos: Sequence[int],
                           legacy=None) -> list[int]:
    """Exact t_i for every ego (same order).  ``legacy(adjacency, i)`` is the fallback reference function."""
    import numpy as np

    egos = list(egos)
    if not egos:
        return []
    state = _state(adjacency)
    if state is None:
        if legacy is None:
            raise ValueError("P4_FAST_PATH_NOT_CERTIFIED_AND_NO_LEGACY")
        return [legacy(adjacency, i) for i in egos]
    A, alter_work = state
    n = A.shape[0]
    idx = np.asarray(egos, dtype=np.int64)
    out = np.empty(len(egos), dtype=np.int64)
    pos = 0
    for block in _blocks(idx, alter_work, n):
        R = A[block]
        M = (R @ A).multiply(R)
        twice = np.asarray(M.sum(axis=1, dtype=np.int64)).ravel()
        out[pos:pos + len(block)] = twice // 2
        pos += len(block)
        del R, M
    return [int(x) for x in out.tolist()]


def alter_work_total(adjacency: Sequence[Sequence[int]]) -> int:
    state = _state(adjacency)
    return int(state[1].sum()) if state is not None else -1


# ------------------------------------------------------------------------------------- NetworkX reference (oracle)
# networkx 3.6 effective_size(G, nodes=[i]) (unweighted, undirected) evaluates nx.ego_graph(G, i, center=False,
# undirected=True), and ego_graph calls G.to_undirected(): a full deep copy of G on EVERY call.  On a shared two-hop
# reference graph (up to ~400k edges) that copy dominated the CPC_group_projection oracle (measured, see
# p4_lane_b/LANE_B_REPORT.md).  Effective size depends only on ego i's induced ego network, so the reference is
# evaluated on exactly that network ({i} | N(i), every tie among those nodes) - the construction the accepted
# assignee_projection redundancy oracle already uses.  Same NetworkX function, same selection (choose_nx), same
# value; only the graph handed to it is the minimal exact one.
NX_REFERENCE_NOTE = ("nx.effective_size on ego i's exact induced ego network {i} | N(i) (per-ego graph; avoids "
                     "nx.ego_graph's G.to_undirected() copy of a shared reference graph on every call)")


def nx_ego_network(adjacency: Sequence[Sequence[int]], i: int):
    import networkx as nx

    members = {i, *adjacency[i]}
    G = nx.Graph()
    G.add_node(i)
    G.add_edges_from((v, x) for v in members for x in adjacency[v] if x in members)
    return G


def nx_per_ego_check(graph: dict, rows: list[dict], *, sample_seed: int, key: str, expected) -> dict:
    """NetworkX reference on the same ego selection as _layer_sidecar_p3.node_oracle (select_oracle_egos + choose_nx).

    ``expected(G_i, i)`` returns the reference value for ``row[key]``.  Returns {checked, max_abs_error}."""
    import _burt_eb20_common as C
    import _layer_sidecar_p3 as L

    adjacency, degree = graph["adjacency"], graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, _, _ = C.select_oracle_egos(graph, list(by_index), sample_seed)
    nx_set = L.choose_nx(adjacency, degree, egos)
    worst = 0.0
    for i in nx_set:
        worst = max(worst, L.err(by_index[i][key], expected(nx_ego_network(adjacency, i), i)))
    return {"checked": len(nx_set), "max_abs_error": worst}


def merge_nx_result(result: dict, nx_check: dict, tol: float, method: str) -> dict:
    """Fold the per-ego NetworkX check into a node_oracle result (status, max_abs_error, details, method)."""
    max_nx = nx_check["max_abs_error"]
    ok = result.get("status") == "PASS" and max_nx <= tol
    details = {**result.get("details", {}), "networkx_checked": nx_check["checked"],
               "networkx_max_abs_error": max_nx, "networkx_reference": NX_REFERENCE_NOTE}
    return {**result, "status": "PASS" if ok else "FAIL",
            "max_abs_error": float(max(result.get("max_abs_error", 0.0), max_nx)), "details": details,
            "method": method}


# ------------------------------------------------------------------------------------------------ resource model
# Degree-vector based (sum_i sum_{j in N(i)} k_j = sum_j k_j^2), evaluated by the harness on the real frozen graph.
# Calibrated 2026-12-09 on measured standalone runs pinned to one CPU like cell_exec (p4_lane_b/measurements,
# LANE_B_REPORT.md "Calibration"): each coefficient is the maximum measured rate (rounded up), the total is multiplied
# by SAFETY.  Measured anchors: CPC_group year_2016 (n 163,939, m 8,339,697, sum_k2 9,023,880,312) compute 94.8 /
# 101.2 s, load+domain 19.1 / 30.5 s, oracle 5.9 / 5.9 s, peak RSS 2.52 GB (at load); CPC_group year_2023 (m
# 10,129,734, sum_k2 12,590,850,620) compute 123.9 s, oracle 6.5 s, peak RSS 3.23 GB (at load); CPC_subclass oracle
# <= 14.9 s; assignee pooled_2016_2025 load 3.1 s, compute 4.0 s, oracle 3.6 s.
CALIBRATION_ID = "P4_LANE_B_20261209_V1"
SAFETY = 1.25
SEC_FIXED = 1.0
SEC_LOAD_PER_EDGE = 3.7e-6        # sidecar loader + domain_check walk, per undirected edge (max measured 3.65e-6)
SEC_LOAD_PER_NODE = 1.5e-5        # node table / P0 assignee loader, per node (max measured 1.44e-5)
SEC_PER_K2 = 1.15e-8              # sparse product + mask + row sums per unit of sum_j k_j^2 (max measured 1.12e-8)
SEC_PER_ARC = 1.0e-7              # CSR build + duplicate check + block row extraction, per stored arc (2m)
SEC_PER_ROW = 2.5e-5              # row dicts + validate + canonical JSONL + merge read-back + gzip/parquet, per row
SEC_ORACLE_FIXED = 20.0           # native subset + NetworkX per-ego subset (both budgeted; dense small layers <= 14.9 s)
SEC_ORACLE_PER_ARC = 1.5e-7       # SparseBurt W, P build per stored arc (measured 1.36e-7)
SEC_ORACLE_PER_SELECTED_ALTER_WORK = 3.5e-8   # W[alters][:, alters] per unit of selected-ego alter degree (3.3e-8)
SEC_ASSIGNEE_ORACLE_FIXED = 2.0   # assignee oracle (unchanged 1.x code): per-ego native + NetworkX on every
SEC_ASSIGNEE_ORACLE_PER_EGO = 1.5e-3   # selected ego (<= 10,000 egos, else 2,025), measured <= 9.96 s
BYTES_BASE = 300_000_000
BYTES_LOAD_PER_EDGE = 320         # transient peak of the sidecar loader (measured 267 / 289 B per edge over base)
BYTES_PER_EDGE_GRAPH = 260        # steady adjacency tuples (both directions) + edge_pairs
BYTES_PER_NODE_GRAPH = 250
BYTES_PER_NODE_ASSIGNEE = 800     # P0 assignee graph dict per node (1.x C.estimate)
BYTES_PER_EDGE_ASSIGNEE = 600
BYTES_PER_ROW = 740               # merged row dicts + JSONL bytes held by the harness
BYTES_PER_ARC_CSR = 9             # int32 indices + int32 data + int64 alter_work share
BYTES_ORACLE_PER_ARC = 32         # SparseBurt W and P (float64 data + int64 indices)
BYTES_PRODUCT_BLOCK = 24 * PRODUCT_NNZ_BUDGET


def _model(graph: dict, *, oracle_seconds: float, steady_bytes: int, load_bytes: int, oracle_bytes: int,
           extra: dict) -> dict:
    import _layer_sidecar_p3 as L

    stats = L.degree_stats(graph)
    n, m, s2 = stats["n"], stats["m"], stats["sum_k2"]
    load = SEC_FIXED + SEC_LOAD_PER_EDGE * m + SEC_LOAD_PER_NODE * n
    compute = SEC_PER_K2 * s2 + SEC_PER_ARC * 2 * m
    rows = SEC_PER_ROW * n
    seconds = SAFETY * (load + compute + rows + oracle_seconds)
    compute_bytes = BYTES_PER_ARC_CSR * 2 * m + BYTES_PRODUCT_BLOCK
    rss = max(load_bytes, steady_bytes + max(compute_bytes, oracle_bytes))
    return {"work_units": int(s2 + 2 * m + n), "est_seconds": float(round(seconds, 3)), "est_peak_rss_bytes": int(rss),
            "est_output_bytes": int(L.output_bytes(n)),
            "model": {"calibration": CALIBRATION_ID, "n": n, "m": m, "sum_k2": s2, "max_degree": stats["max_degree"],
                      "safety": SAFETY, "load_s": round(load, 3), "compute_s": round(compute, 3),
                      "rows_s": round(rows, 3), "oracle_s": round(oracle_seconds, 3), "load_bytes": int(load_bytes),
                      "steady_bytes": int(steady_bytes), "compute_extra_bytes": int(compute_bytes),
                      "oracle_extra_bytes": int(oracle_bytes), **extra}}


def estimate_sidecar(graph: dict, sample_seed: int = 20261208) -> dict:
    import _burt_eb20_common as C
    import _layer_sidecar_p3 as L

    stats = L.degree_stats(graph)
    n, m = stats["n"], stats["m"]
    egos, _, _ = C.select_oracle_egos(graph, range(n), sample_seed)
    d = stats["d"]
    adjacency = graph.get("adjacency")
    if adjacency is not None:
        alter_work = sum(int(d[list(adjacency[i])].sum()) for i in egos)
    else:  # degree-only graph: size-biased mean alter degree
        alter_work = int(sum(int(d[i]) for i in egos) * stats["sum_k2"] / max(1, 2 * m))
    oracle = SEC_ORACLE_FIXED + SEC_ORACLE_PER_ARC * 2 * m + SEC_ORACLE_PER_SELECTED_ALTER_WORK * alter_work
    steady = BYTES_BASE + BYTES_PER_EDGE_GRAPH * m + BYTES_PER_NODE_GRAPH * n + BYTES_PER_ROW * n
    load_bytes = BYTES_BASE + BYTES_LOAD_PER_EDGE * m + BYTES_PER_NODE_GRAPH * n
    return _model(graph, oracle_seconds=oracle, steady_bytes=steady, load_bytes=load_bytes,
                  oracle_bytes=BYTES_ORACLE_PER_ARC * 2 * m, extra={"oracle_selected_egos": len(egos),
                                                                    "oracle_alter_work": int(alter_work)})


def estimate_assignee(graph: dict) -> dict:
    """Assignee path: same compute model; oracle = unchanged 1.x assignee oracle (per-ego native + NetworkX)."""
    import _burt_eb20_common as C

    degree = graph["degree"]
    n = len(degree)
    m = int(graph.get("edge_count", sum(degree) // 2))
    egos, isolates, _ = C.select_oracle_egos(graph, range(n), 20261208)
    oracle = SEC_ASSIGNEE_ORACLE_FIXED + SEC_ASSIGNEE_ORACLE_PER_EGO * len(egos) + 1.0e-7 * sum(
        degree[i] ** 2 for i in egos)
    steady = BYTES_BASE + BYTES_PER_EDGE_ASSIGNEE * m + BYTES_PER_NODE_ASSIGNEE * n + BYTES_PER_ROW * n
    return _model(graph, oracle_seconds=oracle, steady_bytes=steady, load_bytes=steady, oracle_bytes=0,
                  extra={"oracle_selected_egos": len(egos), "oracle_isolates": len(isolates)})
