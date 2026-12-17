"""Plugin: redundancy (Borgatti 1997 binary undirected shortcut) on the binary assignee projection.

redundancy = 2t/n, n = number of ego's alters, t = number of ties among alters (excluding ties to ego).
Native: closure_20261204/native_burt_constraint_methods.py::redundancy_binary (= k - effective_size).
Isolates: 0 by the registered identity (native redundancy_binary and its closure test assert zero for
isolates); the row carries boundary_convention so the value is never mistaken for a measured zero.
P3 (2026-12-08): layer-aware.  DOMAIN["network_layers"] lists every one-mode undirected layer on which the registry
and the queue apply this method; sidecar layers are read through their hash-verified NETWORK_RECEIPT.json.  The
assignee_projection code path (compute, oracle, estimate) is unchanged; sidecar oracles skip the P0 core_constraint
parity (core_constraint is None there) and use independent sparse / native / NetworkX references instead.

P4 Lane B (2026-12-09, 1.2.0): performance only, no formula / convention / parameter change.
* compute_chunk (every layer): t_i comes from _p4_exact_alter_ties.ties_among_alters_many (exact integer row sums of
  (A[block] @ A) o A[block]; identical integer to C.ties_among_alters, Python-loop fallback for uncertified adjacency);
  k, t stay Python ints and 2.0 * t / k is unchanged, so rows are bit-identical.  compute_chunk_v1 keeps the 1.1.0 loop.
* sidecar oracle: NetworkX reference on each selected ego's exact induced ego network (nx.ego_graph deep-copies its
  input graph on every call; with the shared two-hop graph that made CPC_group_projection exceed the 1,800 s wall cap).
  The assignee_projection oracle already used per-ego graphs and is unchanged.
* estimate_work: recalibrated compute term for both paths (_p4_exact_alter_ties); assignee oracle term unchanged.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_exact_alter_ties as X  # noqa: E402

METHOD_ID = "redundancy"
PLUGIN_VERSION = "1.2.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_burt_constraint_methods",)
NATIVE_FUNCTION = "native_burt_constraint_methods.redundancy_binary"
ISOLATE_CONVENTION = "ISOLATE_ZERO_BY_REGISTERED_IDENTITY"
NETWORK_LAYERS = (L.ASSIGNEE, *L.PROJECTION_LAYERS)
DOMAIN = L.domain_block(dict(C.DOMAIN_BINARY), NETWORK_LAYERS)
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "BORGATTI_1997_BINARY_UNDIRECTED_REDUNDANCY_2T_OVER_N",
    "isolate_semantics": "zero_by_registered_identity",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_burt_constraint_methods.py::test_redundancy_binary_matches_degree_minus_effective_size",
    "Borgatti 1997 'A Simpler Alternative': redundancy=2t/n; binary undirected only.",
    formula_source_id="BORGATTI97_effective_size",
    locators="First Run Through; A Simpler Alternative",
)
OUTPUT_COLUMNS = ["node_id", "degree", "ties_among_alters", "redundancy", "boundary_convention", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def _rows(ids, degree, egos, ties_of) -> list[dict]:
    rows = []
    for i in egos:
        k = degree[i]
        if k == 0:
            rows.append({"node_id": ids[i], "degree": 0, "ties_among_alters": 0, "redundancy": 0.0,
                         "boundary_convention": ISOLATE_CONVENTION, "undefined_reason": None})
            continue
        t = ties_of(i)
        rows.append({"node_id": ids[i], "degree": k, "ties_among_alters": t, "redundancy": 2.0 * t / k,
                     "boundary_convention": None, "undefined_reason": None})
    return rows


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    egos = C.check_ego_indices(graph, ego_indices)
    active = [i for i in egos if degree[i] != 0]
    ties = dict(zip(active, X.ties_among_alters_many(adjacency, active, legacy=C.ties_among_alters)))
    return _rows(ids, degree, egos, ties.__getitem__)


def compute_chunk_v1(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    """1.1.0 reference path (Python loop C.ties_among_alters); kept for equivalence tests."""
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    return _rows(ids, degree, C.check_ego_indices(graph, ego_indices), lambda i: C.ties_among_alters(adjacency, i))


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _sidecar_oracle(graph: dict, rows: list[dict], sample_seed: int) -> dict:
    import networkx as nx

    native = C.load_native("native_burt_constraint_methods")
    adjacency, degree = graph["adjacency"], graph["degree"]

    def sparse_expect(ref, i):
        t = ref.ties_among_alters(i)
        return {"ties_among_alters": t, "redundancy": 2.0 * t / ref.degree(i)}

    def native_expect(i):
        return {"redundancy": native.redundancy_binary(C.native_ego_binary_matrix(adjacency, i)[0])[0]}

    def isolate_ok(row):
        return row["redundancy"] == 0.0 and row["boundary_convention"] == ISOLATE_CONVENTION

    result = L.node_oracle(graph, rows, sample_seed=sample_seed, tol=TOLERANCE, isolate_ok=isolate_ok,
                           sparse_expect=sparse_expect, native_expect=native_expect, nx_expect=None,
                           native_cost=L.egonet_cost, method="")
    nx_check = X.nx_per_ego_check(graph, rows, sample_seed=sample_seed, key="redundancy",
                                  expected=lambda G, i: degree[i] - nx.effective_size(G, nodes=[i])[i])
    result = X.merge_nx_result(result, nx_check, TOLERANCE,
                               "sparse A[N,N] tie count + native redundancy_binary on binary ego network (seeded "
                               "subset) + (k - nx.effective_size) on each selected ego's exact induced ego network")
    isolates = [i for i in range(len(degree)) if degree[i] == 0]
    if isolates and float(native.redundancy_binary(C.native_ego_binary_matrix(adjacency, isolates[0])[0])[0]) != 0.0:
        result = {**result, "status": "FAIL"}
    return result


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import networkx as nx

    X.clear_cache()  # compute is finished; release the CSR before the references are built

    if L.is_sidecar(graph):
        return _sidecar_oracle(graph, rows, sample_seed)

    native = C.load_native("native_burt_constraint_methods")
    adjacency, degree = graph["adjacency"], graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(1 for i in isolates
                      if by_index[i]["redundancy"] != 0.0 or by_index[i]["boundary_convention"] != ISOLATE_CONVENTION)
    if isolates:  # native identity for isolates, evaluated directly
        iso_native = native.redundancy_binary(C.native_ego_binary_matrix(adjacency, isolates[0])[0])[0]
        isolate_bad += int(float(iso_native) != 0.0)
    max_native = max_nx = 0.0
    for i in egos:
        A, _ = C.native_ego_binary_matrix(adjacency, i)
        max_native = max(max_native, C.abs_err(by_index[i]["redundancy"], native.redundancy_binary(A)[0]))
        # NetworkX per-node call (unweighted) on ego i's own ego network (effective size only depends on it;
        # a per-ego graph avoids nx.ego_graph copying a large graph on every call): redundancy = n - ES
        members = {i, *adjacency[i]}
        G = nx.Graph()
        G.add_edges_from((v, x) for v in members for x in adjacency[v] if x in members)
        expected = degree[i] - nx.effective_size(G, nodes=[i])[i]
        max_nx = max(max_nx, C.abs_err(by_index[i]["redundancy"], expected))
    max_err = max(max_native, max_nx)
    ok = max_err <= TOLERANCE and isolate_bad == 0
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "native redundancy_binary on binary ego network + (k - nx.effective_size) per node",
                           {"selection": selection, "native_checked": len(egos), "native_max_abs_error": max_native,
                            "networkx_checked": len(egos), "networkx_max_abs_error": max_nx,
                            "isolates_checked": len(isolates), "isolate_convention_failures": isolate_bad})


def estimate_work(graph: dict) -> dict:
    if L.is_sidecar(graph):
        return X.estimate_sidecar(graph)
    return X.estimate_assignee(graph)
