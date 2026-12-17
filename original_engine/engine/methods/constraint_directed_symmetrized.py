"""Plugin: constraint_directed_symmetrized (Everett & Borgatti 2020 directed-binary variant) on citation_directed.

The directed binary network A (A_ij = 1 iff arc i -> j) is symmetrised to the valued network S = A + A.T
(reciprocal ties 2, one-way ties 1) and Burt constraint is evaluated on S:
C_i = sum_{j in N(i)} (p_ij + sum_{q in N(i)} p_iq p_qj)^2, p_ij = S_ij / sum_x S_ix, N(i) = out(i) | in(i).
Native: closure_20261204/native_eb20_directed_constraint.py::directed_constraint_symmetrized (input contract: square,
finite, loopless, binary A), imported from its original path after a sha256 check; never copied or modified.
Arc multiplicity (ARCS.arc_count) is not used: the native contract is binary.  Isolates (no in- or out-arc):
undefined (native NaN -> None, ISOLATE_UNDEFINED).

P3 (2026-12-08) new plugin.  Layer: citation_directed (graph_type one_mode_directed) only.  Cells stay blocked
while the network builders record citation_directed as BLOCKED_DEFINITION_NOT_FROZEN:citation_window_boundary;
the plugin does not choose a boundary.
Oracle: scipy sparse S = A + A.T built from out_adjacency (independent of the compute path), P = D^-1 S, P[i]@P on
every selected ego; native directed_constraint_symmetrized on an exact binary-directed local reduction (alters keep
their full symmetrised strength through reciprocal / one-way leaf stubs; seeded cost-capped subset); nx.constraint on
a bounded nx.DiGraph (NetworkX mutual weights = A + A.T, an independent implementation).
"""
from __future__ import annotations

import hashlib
import importlib.util
import math
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

METHOD_ID = "constraint_directed_symmetrized"
PLUGIN_VERSION = "1.0.0+v34-citation-r1"
UNIT_LEVEL = "node"
NATIVE_NAME = "native_eb20_directed_constraint"
NATIVE_PATH = C.CLOSURE_DIR / f"{NATIVE_NAME}.py"
NATIVE_SHA256 = "5e3020faff030571764d0675c30ce42987a844ae1d447a409aac1c5f8e5302fc"
NATIVE_FUNCTION = f"{NATIVE_NAME}.directed_constraint_symmetrized"
# V3.4 CANDIDATE (R12-B2 T0): the audited R1 internal-window ARCS network (bound to queue layer citation_directed by
# INPUT_LAYER_BINDINGS_P4_V3_4.csv) is declared explicitly; compute path unchanged.
NETWORK_LAYERS = (L.CITATION, "citation_directed__R1_internal_window")
DOMAIN = L.domain_block({"directed": True, "weighted": False, "requires": []}, NETWORK_LAYERS, L.GT_DIRECTED)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_DIRECTED_BINARY_A_PLUS_AT",
    "arc_semantics": "binary_A_ij_1_iff_arc_i_to_j_arc_count_ignored",
    "isolate_semantics": "undefined_null",
}
SOURCE = {
    "registry_row_method_id": METHOD_ID,
    "registry_path": str(C.REGISTRY_PATH),
    "registry_sha256": C.REGISTRY_SHA256,
    "formula_source_ids": C.FORMULA_SOURCE_ID,
    "formula_locators": C.FORMULA_LOCATORS,
    "native_code_paths": [str(NATIVE_PATH)],
    "native_code_sha256": {str(NATIVE_PATH): NATIVE_SHA256},
    "method_test_evidence": "closure_20261204/test_eb20_directed_constraint.py::"
                            "test_constraint_matches_independent_scalar_formula_and_keeps_isolates_undefined",
    "notes": "Registry scope: explicit A+A.T symmetrized directed sensitivity; binary directed loopless input.",
}
OUTPUT_COLUMNS = ["node_id", "degree", "out_degree", "in_degree", "reciprocal_ties", "strength", "constraint",
                  "undefined_reason"]
TOLERANCE = 1e-12
SYM_KEY = "symmetrized_a_plus_at"
_CACHE: dict = {}


# --------------------------------------------------------------------------------------------------- native

def native_failures() -> list[str]:
    if not NATIVE_PATH.is_file():
        return [f"NATIVE_CODE_MISSING:{NATIVE_NAME}.py"]
    if hashlib.sha256(NATIVE_PATH.read_bytes()).hexdigest() != NATIVE_SHA256:
        return [f"NATIVE_CODE_SHA256_MISMATCH:{NATIVE_NAME}.py"]
    return []


def load_native():
    """Import the native module from its original path after hash verification (no bytecode written there)."""
    failures = native_failures()
    if failures:
        raise ImportError(";".join(failures))
    cached = _CACHE.get("native")
    if cached is not None:
        return cached
    spec = importlib.util.spec_from_file_location(f"_shb_native_{NATIVE_NAME}", NATIVE_PATH)
    module = importlib.util.module_from_spec(spec)
    previous = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = previous
    _CACHE["native"] = module
    return module


# --------------------------------------------------------------------------------------------------- domain

def _directed_failures(graph: dict) -> list[str]:
    required = ("node_ids", "out_adjacency", "in_adjacency", "degree", "node_count", "edge_count", "arc_pairs")
    missing = [k for k in required if k not in graph]
    if missing:
        return ["GRAPH_KEY_MISSING:" + ",".join(missing)]
    ids, out_adj, in_adj, degree = graph["node_ids"], graph["out_adjacency"], graph["in_adjacency"], graph["degree"]
    n = len(ids)
    if not (len(out_adj) == len(in_adj) == len(degree) == graph["node_count"] == n):
        return ["NODE_LENGTH_MISMATCH"]
    failures = []
    if len(set(ids)) != n:
        failures.append("DUPLICATE_NODE_ID")
    loop = unsorted = out_of_range = 0
    transposed: list[list[int]] = [[] for _ in range(n)]
    for i, outs in enumerate(out_adj):
        prev = -1
        for j in outs:
            if j <= prev:
                unsorted += 1
            prev = j
            if not 0 <= j < n:
                out_of_range += 1
                continue
            if j == i:
                loop += 1
            transposed[j].append(i)
    if loop:
        failures.append("SELF_LOOP_NOT_IN_DOMAIN")
    if unsorted:
        failures.append("OUT_ADJACENCY_NOT_SORTED_UNIQUE")
    if out_of_range:
        failures.append("ARC_INDEX_OUT_OF_RANGE")
    if any(tuple(t) != tuple(x) for t, x in zip(transposed, in_adj)):
        failures.append("IN_ADJACENCY_NOT_TRANSPOSE_OF_OUT")
    if any(d != len(set(o) | set(x)) for d, o, x in zip(degree, out_adj, in_adj)):
        failures.append("DEGREE_NOT_DISTINCT_IN_OUT_NEIGHBOURS")
    arcs = sum(len(o) for o in out_adj)
    if arcs != graph["edge_count"] or len(graph["arc_pairs"]) != arcs:
        failures.append("ARC_COUNT_MISMATCH")
    elif any(pair != (ids[i], ids[j]) for pair, (i, j) in zip(graph["arc_pairs"],
                                                                ((i, j) for i, o in enumerate(out_adj) for j in o))):
        failures.append("ARC_PAIRS_NOT_ALIGNED_WITH_OUT_ADJACENCY")
    for key in ("weights", "edge_weights", "tie_weights"):
        if key in graph:
            failures.append(f"WEIGHTED_INPUT_NOT_IN_DOMAIN:{key}")
    return failures


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or _directed_failures(graph) or native_failures()


# --------------------------------------------------------------------------------------------------- compute

def _symmetrize(out_adj, in_adj) -> dict:
    """S = A + A.T as sorted neighbour tuples with weights in {1, 2}."""
    adjacency, weights, strength = [], [], []
    for outs, ins in zip(out_adj, in_adj):
        out_set, in_set = set(outs), set(ins)
        nbrs = tuple(sorted(out_set | in_set))
        w = tuple(float((j in out_set) + (j in in_set)) for j in nbrs)
        adjacency.append(nbrs)
        weights.append(w)
        strength.append(float(len(outs) + len(ins)))
    return {"adjacency": tuple(adjacency), "weights": tuple(weights), "strength": tuple(strength)}


def prepare_graph(graph: dict, window_id: str) -> dict:
    """Return a NEW graph dict carrying the symmetrised S = A + A.T once per cell (input never mutated)."""
    if not all(k in graph for k in ("out_adjacency", "in_adjacency")):
        return dict(graph)  # domain_check reports the missing keys
    return {**graph, SYM_KEY: _symmetrize(graph["out_adjacency"], graph["in_adjacency"])}


def _sym(graph: dict) -> dict:
    if SYM_KEY in graph:
        return graph[SYM_KEY]
    hit = _CACHE.get("sym")
    if hit is not None and hit[0] is graph["out_adjacency"]:
        return hit[1]
    sym = _symmetrize(graph["out_adjacency"], graph["in_adjacency"])
    _CACHE["sym"] = (graph["out_adjacency"], sym)
    return sym


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    sym = _sym(graph)
    adjacency, weights, strength = sym["adjacency"], sym["weights"], sym["strength"]
    ids, out_adj, in_adj = graph["node_ids"], graph["out_adjacency"], graph["in_adjacency"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        k = len(adjacency[i])
        base = {"node_id": ids[i], "degree": k, "out_degree": len(out_adj[i]), "in_degree": len(in_adj[i]),
                "reciprocal_ties": sum(1 for w in weights[i] if w == 2.0), "strength": strength[i]}
        if k == 0:
            rows.append({**base, "constraint": None, "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        rows.append({**base, "constraint": C.ego_weighted_constraint(adjacency, weights, strength, i),
                     "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


# --------------------------------------------------------------------------------------------------- oracle

def _independent_sym(graph: dict) -> tuple[tuple, tuple]:
    """S = A + A.T via scipy from out_adjacency only (independent of _symmetrize and of in_adjacency)."""
    import numpy as np
    from scipy import sparse

    n = len(graph["node_ids"])
    indptr, flat = L.adjacency_csr(graph["out_adjacency"])
    A = sparse.csr_matrix((np.ones(flat.size), flat, indptr), shape=(n, n))
    S = (A + A.T).tocsr()
    S.sort_indices()
    adjacency = tuple(tuple(S.indices[S.indptr[i]:S.indptr[i + 1]].tolist()) for i in range(n))
    weights = tuple(tuple(S.data[S.indptr[i]:S.indptr[i + 1]].tolist()) for i in range(n))
    return adjacency, weights


def native_directed_stub_matrix(out_adj, adjacency, weights, i):
    """Exact binary-directed local reduction of ego i: ego, alters (every arc among them), and leaf stubs carrying
    each alter's outside symmetrised strength r (floor(r/2) reciprocal stubs + r mod 2 one-way stub)."""
    import numpy as np

    local = [i, *adjacency[i]]
    pos = {v: t for t, v in enumerate(local)}
    extra = []
    for q in adjacency[i]:
        r = int(round(sum(w for x, w in zip(adjacency[q], weights[q]) if x not in pos)))
        extra.append((pos[q], r // 2, r % 2))
    size = len(local) + sum(a + b for _, a, b in extra)
    A = np.zeros((size, size), dtype=np.float64)
    for v in local:
        for x in out_adj[v]:
            if x in pos:
                A[pos[v], pos[x]] = 1.0
    nxt = len(local)
    for row, recip, single in extra:
        for _ in range(recip):
            A[row, nxt] = A[nxt, row] = 1.0
            nxt += 1
        for _ in range(single):
            A[row, nxt] = 1.0
            nxt += 1
    return A


def _native_cost(adjacency, degree, i) -> int:
    k = degree[i]
    size = 1 + k + 2 * sum(degree[q] for q in adjacency[i])
    return 3 * (size * size + L.native_local_cost(adjacency, degree, i))


def _nx_check(graph: dict, by_index: dict, egos: list[int], adjacency) -> tuple[int, float]:
    import networkx as nx

    out_adj, degree = graph["out_adjacency"], graph["degree"]
    chosen = L.choose_nx(adjacency, degree, egos)
    keep = set()
    for i in chosen:
        keep.add(i)
        keep.update(adjacency[i])
    G = nx.DiGraph()
    G.add_nodes_from(sorted(keep))
    for v in range(len(out_adj)):  # every arc touching a kept node, in either direction
        for x in out_adj[v]:
            if v in keep or x in keep:
                G.add_edge(v, x)
    max_err = 0.0
    for i in chosen:
        max_err = max(max_err, L.err(by_index[i]["constraint"], nx.constraint(G, nodes=[i])[i]))
    return len(chosen), max_err


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    native = load_native()
    adjacency, weights = _independent_sym(graph)
    degree = graph["degree"]
    out_adj, in_adj = graph["out_adjacency"], graph["in_adjacency"]
    strength = tuple(math.fsum(w) for w in weights)
    sub = {**graph, "adjacency": adjacency}

    def native_expect(i):
        return {"constraint": float(native.directed_constraint_symmetrized(
            native_directed_stub_matrix(out_adj, adjacency, weights, i))["constraint"][0])}

    def row_check(row, i):
        return (row["degree"] == len(adjacency[i]) == degree[i] and row["out_degree"] == len(out_adj[i])
                and row["in_degree"] == len(in_adj[i]) and row["strength"] == strength[i]
                and row["reciprocal_ties"] == sum(1 for w in weights[i] if w == 2.0))

    isolates = [i for i in range(len(degree)) if degree[i] == 0]
    native_isolate_nan = True
    if isolates:
        import numpy as np
        native_isolate_nan = math.isnan(float(native.directed_constraint_symmetrized(np.zeros((1, 1)))["constraint"][0]))
    result = L.node_oracle(
        sub, rows, sample_seed=sample_seed, tol=TOLERANCE, weights=weights, native_cost=_native_cost,
        isolate_ok=lambda r: r["constraint"] is None and r["undefined_reason"] == "ISOLATE_UNDEFINED",
        row_check=row_check,
        sparse_expect=lambda ref, i: {"constraint": ref.ego(i)["total"]},
        native_expect=native_expect,
        method="scipy sparse S=A+A.T from out_adjacency, P[i]@P on every selected ego + native "
               "directed_constraint_symmetrized on exact binary-directed stub reduction (seeded subset) + "
               "nx.constraint on a bounded nx.DiGraph (mutual weights)")
    by_index = C.index_rows(graph, rows, "node_id")
    egos, _, _ = C.select_oracle_egos(graph, list(by_index), sample_seed)
    n_nx, nx_err = _nx_check(graph, by_index, egos, adjacency)
    details = {**result["details"], "networkx_checked": n_nx, "networkx_max_abs_error": nx_err,
               "native_isolate_is_nan": native_isolate_nan}
    max_err = max(result["max_abs_error"], nx_err)
    ok = result["status"] == "PASS" and nx_err <= TOLERANCE and native_isolate_nan
    return {**result, "status": "PASS" if ok else "FAIL", "max_abs_error": max_err, "details": details}


def estimate_work(graph: dict) -> dict:
    """Weighted Burt on S (sum k^2 over distinct in/out neighbours) + out/in/arc_pairs + S tuples in memory."""
    return L.estimate(graph, compute="burt", rows=len(graph["degree"]), weighted=True, extra_rss_per_edge=420.0)
