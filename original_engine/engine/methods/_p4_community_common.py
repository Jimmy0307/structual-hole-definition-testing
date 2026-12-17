"""P4 community lane shared helpers (NOT a plugin; no METHOD_ID) for HIS and MaxD_objective_restricted.

Governing decision: p4_definitions/RESEARCHER_DECISIONS_P4.md R1-Q2 (verbatim, all six points).

Partition (R1-Q2 point 1/2).  ANALYST-DEFINED primary benchmark partition, NOT the original paper's community
definition (Lou & Tang 2013 used subject areas / companies / an alpha-beta clustering, PDF p.7): Louvain modularity,
resolution 1.0, fixed seed 20261203, unweighted, networkx 3.6.1 ``louvain_communities`` on the WHOLE window graph
(isolates stay singleton communities; Louvain only ever merges neighbours, so every community lies inside one connected
component -- asserted).  The graph is built deterministically (nodes 0..n-1 in harness node order, edges i<j in
adjacency order), communities are relabelled by their smallest member index, and the membership is bound by SHA-256.

Disconnected graphs (R1-Q2 point 4).  HIS is evaluated with WHOLE-GRAPH semantics (all communities C of the window):
I(v, C_i) only propagates along edges, so a component's rows depend only on that component; columns of communities
outside the component stay 0, and beta_|S| does not depend on l.  Running the native solver once per connected
component that holds >= 2 communities is therefore an exact decomposition (tests compare it with a literal whole-graph
enumeration).  A component holding a single community (including every isolate) has H(v, S) = 0 for every |S| >= 2
by Definition 2 / Eq. 3, so its score is exactly 0 by definition; such rows carry an explicit domain status instead of
being silently mixed with computed values.  PageRank authority (Eq. 4 initialisation) is the whole-graph PageRank.

Native binding.  diffusion/his_core.py is sha256-verified and imported read-only from its original path (bytecode
writing disabled): HIS calls ``solve`` (and its ``optimized_step`` / ``subset_terms``), MaxD calls
``maxd_partition_objective``.  PageRank is an EXACT PORT of the computational statements of
diffusion/run_diffusion.py::pagerank (the native function also writes a receipt into the historical diffusion
folder and therefore must not be called).  No formula is changed.
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import platform
import sys
import time
from itertools import combinations
from pathlib import Path
from typing import Any

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

REVISION_ROOT = C.INVENTORY_ROOT.parent
S_ROOT = Path(_HERE).parent
IMPL_DIR = S_ROOT / "p4_impl" / "community"
DECISIONS = S_ROOT / "p4_definitions" / "RESEARCHER_DECISIONS_P4.md"

LAYERS = ("assignee_projection", "CPC_subclass_projection", "CPC_group_projection")
NETWORKX_VERSION = "3.6.1"
NATIVE = {
    "his_core": (REVISION_ROOT / "diffusion" / "his_core.py",
                 "1365cb5f6eb8e7b2377a997c77df445234e3b2ec0ecd57a393dec1227a7ba09b"),
}
PAGERANK_REFERENCE = (REVISION_ROOT / "diffusion" / "run_diffusion.py",
                      "f89b715c31affce5e79c26966bbb0cf28780dd4e3dc693c30081304cbb6f33d7")
LOU13_PDF = ("2488388.2488461.pdf", "d8f3c8601ec468401981e5d7690524de735c578fdd06a5044fd41216fbb8fa1a")

PRIMARY_SEED = 20261203
PRIMARY_RESOLUTION = 1.0


def partition_spec(resolution: float = PRIMARY_RESOLUTION, seed: int = PRIMARY_SEED,
                   role: str = "PRIMARY_BENCHMARK_PARTITION") -> dict:
    """Frozen partition contract (enters PARAMETERS and therefore the parameter hash)."""
    return {
        "partition_role": f"ANALYST_DEFINED_{role} (RESEARCHER_DECISIONS_P4 R1-Q2); NOT the original paper's "
                          "community definition (Lou & Tang 2013 PDF p.7: subject areas / companies / alpha-beta "
                          "overlapping clustering)",
        "algorithm": "Louvain modularity maximisation: networkx.algorithms.community.louvain_communities",
        "networkx_version": NETWORKX_VERSION,
        "resolution": float(resolution),
        "seed": int(seed),
        "weight": "None (unweighted: every binary tie counts 1)",
        "threshold": 1e-07,
        "max_level": None,
        "graph_scope": "WHOLE_WINDOW_GRAPH (every component; isolates are singleton communities)",
        "graph_construction": "nx.Graph(); add_nodes_from(range(n)) in harness node order (node_ids ascending); "
                              "add_edge(i, j) for i ascending and j in adjacency[i] ascending with i < j",
        "community_labelling": "communities sorted by smallest member index; community_id = 0..l-1",
        "membership_hash": "sha256 of UTF-8 lines 'node_id<TAB>community_id<LF>' in harness node order",
    }


# --------------------------------------------------------------------------------------------- hashing / native

def sha256_file(path: Path) -> str:
    return L.sha256_file(path)


HELPER_PATH = Path(__file__).resolve()


def native_failures(names=("his_core",)) -> list[str]:
    out = []
    for name in names:
        path, sha = NATIVE[name]
        if not path.is_file():
            out.append(f"NATIVE_CODE_MISSING:{path.name}")
        elif sha256_file(path) != sha:
            out.append(f"NATIVE_CODE_SHA256_MISMATCH:{path.name}")
    return out


_LOADED: dict[str, Any] = {}


def load_native(name: str = "his_core"):
    """Hash-verified, read-only import of a native module from its original path (no __pycache__ written)."""
    failures = native_failures((name,))
    if failures:
        raise ImportError(";".join(failures))
    hit = _LOADED.get(name)
    path = NATIVE[name][0]
    if hit is not None:
        return hit
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec = importlib.util.spec_from_file_location(f"p4community_native_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    if Path(module.__file__).resolve() != path.resolve():
        raise ImportError(f"NATIVE_MODULE_SHADOWED:{name}")
    _LOADED[name] = module
    return module


def source_block(method_id: str, locators: str, native_function: str, binding: str, notes: str) -> dict:
    path, sha = NATIVE["his_core"]
    return {
        "registry_row_method_id": method_id,
        "registry_path": str(C.REGISTRY_PATH),
        "registry_sha256": C.REGISTRY_SHA256,
        "registry_gate_original": "BASELINE_STATUS_CARRIED_OR_EXCEPTION / restricted (unchanged)",
        "governing_decision": {"path": str(DECISIONS), "item": "R1-Q2 points 1-6"},
        "formula_source_ids": "LOU13_HIS / LouTang2013_MaxD_Eq7_DisjointPartition_UnitUndirected_Restricted",
        "formula_locators": locators,
        "source_pdf": {"file": LOU13_PDF[0], "sha256": LOU13_PDF[1]},
        "native_function": native_function,
        "native_binding": binding,
        "native_code_paths": [str(path)],
        "native_code_sha256": {str(path): sha},
        "pagerank_port_reference": {"path": str(PAGERANK_REFERENCE[0]), "sha256": PAGERANK_REFERENCE[1],
                                    "function": "pagerank (statements ported; native not called: it writes files)"},
        "plugin_helper_path": str(HELPER_PATH),
        "plugin_helper_sha256": sha256_file(HELPER_PATH),
        "plugin_estimate_helper_path": str(HELPER_PATH.with_name("_p4_community_estimate.py")),
        "plugin_estimate_helper_sha256": sha256_file(HELPER_PATH.with_name("_p4_community_estimate.py")),
        "notes": notes,
    }


def domain() -> dict:
    return L.domain_block({"directed": False, "weighted": False, "requires": [],
                           "disconnected_graphs": "whole-graph semantics; per-component exact decomposition"},
                          LAYERS)


def domain_failures(graph: dict, dom: dict) -> list[str]:
    failures = L.layer_failures(graph, dom)
    if failures:
        return failures
    failures = C.binary_graph_failures(graph, ()) + native_failures()
    try:
        import networkx as nx
        if nx.__version__ != NETWORKX_VERSION:
            failures.append(f"NETWORKX_VERSION_MISMATCH:{nx.__version__}!={NETWORKX_VERSION}")
    except ImportError:
        failures.append("NETWORKX_NOT_AVAILABLE")
    return failures


# --------------------------------------------------------------------------------------------- graph primitives

def csr(graph: dict):
    """Binary symmetric CSR (int32 ones, sorted indices) from the harness adjacency."""
    import numpy as np
    from scipy import sparse

    indptr, flat = L.adjacency_csr(graph["adjacency"])
    n = len(graph["adjacency"])
    A = sparse.csr_matrix((np.ones(flat.size, dtype=np.int32), flat, indptr), shape=(n, n))
    A.sort_indices()
    return A


def upper_edges(A):
    """(m, 2) int32 array of edges i < j in CSR order (the native MaxD edge-array shape)."""
    import numpy as np
    from scipy import sparse

    upper = sparse.triu(A, k=1, format="coo")
    order = np.lexsort((upper.col, upper.row))
    return np.column_stack((upper.row[order], upper.col[order])).astype(np.int32)


def components(A):
    """Connected components relabelled 0.. by smallest member index; returns (labels int64, sizes int64)."""
    import numpy as np
    from scipy.sparse.csgraph import connected_components

    n = A.shape[0]
    if n == 0:
        return np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64)
    _, raw = connected_components(A, directed=False)
    first = np.full(raw.max() + 1, n, dtype=np.int64)
    np.minimum.at(first, raw, np.arange(n, dtype=np.int64))
    order = np.argsort(first, kind="stable")
    relabel = np.empty_like(order)
    relabel[order] = np.arange(order.size)
    labels = relabel[raw].astype(np.int64)
    return labels, np.bincount(labels).astype(np.int64)


def nx_graph(graph: dict):
    """Deterministic networkx graph of the frozen construction order (see partition_spec)."""
    import networkx as nx

    G = nx.Graph()
    G.add_nodes_from(range(len(graph["adjacency"])))
    for i, nbrs in enumerate(graph["adjacency"]):
        for j in nbrs:
            if i < j:
                G.add_edge(i, j)
    return G


def membership_sha256(node_ids, labels) -> str:
    h = hashlib.sha256()
    for node, c in zip(node_ids, labels):
        h.update(f"{node}\t{int(c)}\n".encode("utf-8"))
    return h.hexdigest()


def louvain_partition(graph: dict, spec: dict, G=None) -> tuple[Any, dict]:
    """Run the frozen Louvain contract; returns (labels int32, receipt)."""
    import networkx as nx
    import numpy as np

    if nx.__version__ != spec["networkx_version"]:
        raise ValueError(f"NETWORKX_VERSION_MISMATCH:{nx.__version__}")
    t0 = time.perf_counter()
    G = nx_graph(graph) if G is None else G
    communities = nx.community.louvain_communities(G, weight=None, resolution=spec["resolution"],
                                                   threshold=spec["threshold"], max_level=spec["max_level"],
                                                   seed=spec["seed"])
    communities = sorted((sorted(c) for c in communities), key=lambda c: c[0])
    n = len(graph["adjacency"])
    labels = np.full(n, -1, dtype=np.int32)
    for cid, members in enumerate(communities):
        labels[members] = cid
    if n and (labels.min() < 0 or sum(map(len, communities)) != n):
        raise ValueError("PARTITION_NOT_DISJOINT_EXHAUSTIVE")
    modularity = float(nx.community.modularity(G, [set(c) for c in communities], weight=None,
                                               resolution=spec["resolution"])) if G.number_of_edges() else None
    sizes = np.bincount(labels, minlength=len(communities)) if n else np.zeros(0, dtype=np.int64)
    receipt = {
        "algorithm": spec["algorithm"], "networkx_version": nx.__version__, "python_version": platform.python_version(),
        "resolution": spec["resolution"], "seed": spec["seed"], "weight": spec["weight"],
        "community_count": len(communities), "singleton_communities": int((sizes == 1).sum()),
        "largest_community": int(sizes.max(initial=0)), "modularity": modularity,
        "membership_sha256": membership_sha256(graph["node_ids"], labels),
        "membership_int32_sha256": hashlib.sha256(labels.tobytes()).hexdigest(),
        "partition_spec_sha256": hashlib.sha256(_canonical(spec)).hexdigest(),
        "seconds": time.perf_counter() - t0,
    }
    return labels, receipt


def _canonical(value) -> bytes:
    import json

    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def community_component_check(labels, comp) -> None:
    """Every community must lie inside one connected component (Louvain only merges neighbours)."""
    import numpy as np

    if labels.size == 0:
        return
    first = np.full(int(labels.max()) + 1, -1, dtype=np.int64)
    first[labels] = comp
    if not np.array_equal(first[labels], comp):
        raise ValueError("COMMUNITY_SPANS_MULTIPLE_COMPONENTS")


# --------------------------------------------------------------------------------------------- PageRank (port)

def pagerank_port(a):
    """EXACT PORT of diffusion/run_diffusion.py::pagerank statements (damping .85, uniform teleport, uniform dangling
    redistribution, inf-norm tolerance 1e-13, <= 10,000 iterations).  The native's NetworkX parity assertion and
    receipt write are left out here; the NetworkX parity is executed by the plugin oracle instead."""
    import numpy as np

    n = a.shape[0]
    if n == 0:
        return np.zeros(0), {"iterations": 0, "last_increment": 0.0}
    degree = np.diff(a.indptr)
    inverse = np.divide(1., degree, out=np.zeros(n), where=degree > 0)
    transition = a.astype(float).multiply(inverse[:, None]).tocsr()
    r = np.full(n, 1. / n)
    damping = .85
    tolerance = 1e-13
    for iteration in range(1, 10001):
        nxt = (1 - damping) / n + damping * (transition.T @ r + float(r[degree == 0].sum()) / n)
        delta = float(np.max(np.abs(nxt - r)))
        r = nxt
        if delta <= tolerance:
            break
    else:
        raise RuntimeError('PageRank convergence failure')
    assert np.isclose(r.sum(), 1., atol=1e-12)
    return r, {"iterations": iteration, "last_increment": delta}


PAGERANK_PARAMETERS = {
    "algorithm": "PageRank power iteration (Lou13 Sec.3.1 PDF p.4: 'PageRank [27] or HITS [17]'; PageRank chosen)",
    "implementation": "exact port of revision_20261203/diffusion/run_diffusion.py::pagerank",
    "damping": 0.85, "teleportation": "uniform", "dangling_nodes": "uniform redistribution",
    "tolerance_inf_norm": 1e-13, "max_iterations": 10000, "graph": "whole window graph, unweighted",
}


# --------------------------------------------------------------------------------------------- domain summary

def domain_summary(labels, comp, comp_sizes) -> dict:
    import numpy as np

    n = int(labels.size)
    if n == 0:
        return {"nodes": 0, "components": 0, "isolates": 0, "communities": 0}
    per_comp = np.zeros(comp_sizes.size, dtype=np.int64)
    pairs = np.unique(np.stack([comp, labels.astype(np.int64)]), axis=1)
    np.add.at(per_comp, pairs[0], 1)
    multi = per_comp >= 2
    return {
        "nodes": n, "components": int(comp_sizes.size), "isolates": int((comp_sizes == 1).sum()),
        "largest_component": int(comp_sizes.max()), "communities": int(labels.max()) + 1,
        "components_with_ge2_communities": int(multi.sum()),
        "nodes_in_ge2_community_components": int(comp_sizes[multi].sum()),
        "usable_communities_in_ge2_components": int(per_comp[multi].sum()),
        "max_communities_in_one_component": int(per_comp.max()),
    }


def per_component_communities(labels, comp, n_comp: int):
    """count of distinct communities per component (int64 array)."""
    import numpy as np

    per = np.zeros(n_comp, dtype=np.int64)
    if labels.size:
        pairs = np.unique(np.stack([comp, labels.astype(np.int64)]), axis=1)
        np.add.at(per, pairs[0], 1)
    return per


# --------------------------------------------------------------------------------------------- HIS evaluation

HIS_STATUS_COMPUTED = "COMPUTED_NATIVE_SOLVE_COMPONENT_GE2_COMMUNITIES"
HIS_STATUS_SINGLE = "ZERO_BY_DEFINITION_SINGLE_COMMUNITY_COMPONENT"
HIS_STATUS_ISOLATE = "ZERO_BY_DEFINITION_ISOLATE_SINGLETON_COMMUNITY"


def component_blocks(comp, comp_sizes, per_comm):
    """[(component id, sorted node indices)] for components holding >= 2 communities."""
    import numpy as np

    order = np.argsort(comp, kind="stable")
    bounds = np.concatenate([[0], np.cumsum(comp_sizes)])
    return [(int(c), order[bounds[c]:bounds[c + 1]]) for c in np.flatnonzero(per_comm >= 2)]


def local_membership(labels_sub):
    import numpy as np

    uniq, local = np.unique(labels_sub, return_inverse=True)
    return local[:, None] == np.arange(uniq.size)[None, :]


def his_whole_graph(A, labels, authority, solve, alpha=.3, tolerance=1e-12, max_iterations=10000) -> dict:
    """Native solve per component with >= 2 communities; exact zeros elsewhere (see module docstring)."""
    import numpy as np

    n = A.shape[0]
    comp, comp_sizes = components(A)
    community_component_check(labels, comp)
    per_comm = per_component_communities(labels, comp, comp_sizes.size)
    score = np.zeros(n, dtype=np.float64)
    best = np.full(n, -1, dtype=np.int64)
    status = np.where(comp_sizes[comp] == 1, 1, 2).astype(np.int8)   # 1 isolate, 2 single-community, 3 computed
    conv = []
    for cid, idx in component_blocks(comp, comp_sizes, per_comm):
        sub = A[idx][:, idx].tocsr()
        sub.sort_indices()
        _, s, b, _, info, _ = solve(sub, local_membership(labels[idx]), authority[idx], alpha=alpha,
                                    tolerance=tolerance, max_iterations=max_iterations)
        score[idx] = s
        best[idx] = b
        status[idx] = 3
        conv.append({"component": cid, "nodes": int(idx.size), "communities": int(per_comm[cid]),
                     "iterations": info["iterations"], "fixed_point_residual": info["fixed_point_residual"],
                     "solver_seconds": info["solver_seconds"]})
    return {"score": score, "best": best, "status": status, "comp": comp, "comp_sizes": comp_sizes,
            "per_comm": per_comm, "convergence": conv}


STATUS_TEXT = {1: HIS_STATUS_ISOLATE, 2: HIS_STATUS_SINGLE, 3: HIS_STATUS_COMPUTED}


def convergence_summary(conv: list[dict]) -> dict:
    if not conv:
        return {"components_solved": 0}
    big = max(conv, key=lambda c: c["nodes"])
    return {"components_solved": len(conv), "max_iterations": max(c["iterations"] for c in conv),
            "max_fixed_point_residual": max(c["fixed_point_residual"] for c in conv),
            "solver_seconds_total": sum(c["solver_seconds"] for c in conv), "largest_solved_component": big}


# --------------------------------------------------------------------------------------------- independent oracles

def beta(q: int) -> float:
    return .5 - .5 ** q


def literal_his(A, membership, authority, alpha=.3, eps=0.0, max_iter=20000):
    """Literal Lou13 Algorithm 1 (PDF p.5) by explicit subset enumeration (independent of his_core): for every subset
    S of the columns with |S| >= 2, H(u,S) = min_{j in S} I(u,j) (Eq.3); P(u,i) = max_{S contains i} alpha I(u,i) +
    beta_S H(u,S); I'(v,i) = max(I(v,i), max_{u ~ v} P(u,i)) (Eq.2); iterate from Eq.4 until the max increment <= eps
    (eps = 0: exact stationarity).  Returns (I, score) with score(v) = max_{|S|>=2} beta_S H(v,S)."""
    import numpy as np

    n, l = membership.shape
    I = np.where(membership, authority[:, None], 0.)
    subsets = [s for q in range(2, l + 1) for s in combinations(range(l), q)]
    rows = [A.indices[A.indptr[v]:A.indptr[v + 1]] for v in range(n)]
    for _ in range(max_iter):
        P = np.zeros_like(I)
        for S in subsets:
            h = beta(len(S)) * I[:, list(S)].min(axis=1)
            for i in S:
                np.maximum(P[:, i], alpha * I[:, i] + h, out=P[:, i])
        nxt = I.copy()
        for v in range(n):
            if rows[v].size:
                np.maximum(nxt[v], P[rows[v]].max(axis=0), out=nxt[v])
        delta = float(np.max(nxt - I)) if I.size else 0.0
        I = nxt
        if delta <= eps:
            break
    else:
        raise RuntimeError("LITERAL_HIS_NOT_CONVERGED")
    score = np.zeros(n)
    for S in subsets:
        np.maximum(score, beta(len(S)) * I[:, list(S)].min(axis=1), out=score)
    return I, score


def independent_his(A, membership, authority, alpha=.3, eps=1e-15, max_iter=20000):
    """Independently coded vectorised Algorithm 1 (oracle only; no his_core code): reinforcement by an explicit
    descending loop over subset size q (best S of size q containing i = i plus the q-1 largest other columns, i.e.
    beta_q * s_q for every column ranked <= q), neighbour maxima through scipy sparse column products."""
    import numpy as np
    from scipy import sparse

    n, l = membership.shape
    I = np.where(membership, authority[:, None], 0.)
    betas = np.array([beta(q) for q in range(l + 1)])
    A = sparse.csr_matrix(A, dtype=np.float64)
    for _ in range(max_iter):
        order = np.argsort(-I, axis=1, kind="mergesort")
        rank = np.empty_like(order)
        np.put_along_axis(rank, order, np.arange(1, l + 1)[None, :].repeat(n, axis=0), axis=1)
        s = np.take_along_axis(I, order, axis=1)
        best_from = np.zeros((n, l + 2))           # best_from[:, q] = max_{q' >= q} beta_q' * s_q' (q-th largest)
        if l >= 2:
            vals = betas[None, 2:l + 1] * s[:, 1:l]
            best_from[:, 2:l + 1] = np.maximum.accumulate(vals[:, ::-1], axis=1)[:, ::-1]
        reinforcement = np.take_along_axis(best_from, np.maximum(rank, 2), axis=1)
        broadcast = alpha * I + reinforcement
        received = np.zeros_like(I)
        for j in range(l):
            received[:, j] = A.multiply(broadcast[:, j][None, :]).max(axis=1).toarray().ravel()
        nxt = np.maximum(I, received)
        delta = float(np.max(nxt - I)) if I.size else 0.0
        I = nxt
        if delta <= eps:
            break
    else:
        raise RuntimeError("INDEPENDENT_HIS_NOT_CONVERGED")
    s = -np.sort(-I, axis=1)
    score = (s[:, 1:] * betas[None, 2:l + 1]).max(axis=1) if l >= 2 else np.zeros(n)
    return I, score
