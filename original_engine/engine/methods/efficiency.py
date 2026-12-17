"""Plugin: efficiency (Borgatti 1997 binary undirected shortcut), effective size divided by degree.

efficiency = (k - 2t/k) / k, k = number of ego's alters, t = number of ties among alters (excluding ties to ego).
Native: closure_20261204/native_burt_constraint_methods.py::efficiency_binary (imported from its original path
after sha256 check).  Isolates: undefined (the native returns NaN; the row carries None + ISOLATE_UNDEFINED).

P3 (2026-12-08) new plugin.  Layers: the one-mode undirected sidecar projections (CPC_subclass_projection,
CPC_group_projection, inventor_projection).  Registry scope: "Borgatti 1997 binary undirected simplification only;
no valued-network or native two-mode substitution", so citation_directed and inventor_patent_incidence are not
declared; assignee_projection cells are REUSE_ACCEPTED ("Do not rerun") and are not declared either.
Oracle: scipy sparse A[N,N] tie count on every selected ego, native efficiency_binary on the binary ego network
(seeded cost-capped subset), nx.effective_size / k on each selected ego's exact induced ego network.

P4 Lane B (2026-12-09, 1.1.0): performance only, no formula / convention / parameter change.
* compute_chunk: t_i comes from _p4_exact_alter_ties.ties_among_alters_many (exact integer row sums of
  (A[block] @ A) o A[block]; identical integer to C.ties_among_alters, Python-loop fallback for uncertified adjacency);
  k, t stay Python ints and the row expression (k - 2.0 * t / k) / k is unchanged, so rows are bit-identical.
  compute_chunk_v1 keeps the 1.0.0 loop as the reference.
* oracle: the NetworkX reference is evaluated on each selected ego's exact induced ego network instead of one shared
  two-hop graph (nx.ego_graph deep-copies its input graph on every call; that copy made the CPC_group_projection
  year_2016 oracle exceed the 1,800 s wall cap).  Same selection, same NetworkX function, same tolerance.
* estimate_work: recalibrated for the new compute + oracle (_p4_exact_alter_ties.estimate_sidecar).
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

METHOD_ID = "efficiency"
PLUGIN_VERSION = "1.1.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_burt_constraint_methods",)
NATIVE_FUNCTION = "native_burt_constraint_methods.efficiency_binary"
NETWORK_LAYERS = L.PROJECTION_LAYERS
DOMAIN = L.domain_block({"directed": False, "weighted": False, "requires": []}, NETWORK_LAYERS)
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "BORGATTI_1997_BINARY_UNDIRECTED_EFFICIENCY_ES_OVER_N",
    "isolate_semantics": "undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_burt_constraint_methods.py::test_efficiency_binary_matches_effective_size_over_degree",
    "Borgatti 1997 'A Simpler Alternative': ES = n - 2t/n, efficiency = ES/n; binary undirected only.",
    formula_source_id="BORGATTI97_effective_size",
    locators="First Run Through; A Simpler Alternative",
)
OUTPUT_COLUMNS = ["node_id", "degree", "ties_among_alters", "efficiency", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def _rows(ids, degree, egos, ties_of) -> list[dict]:
    rows = []
    for i in egos:
        k = degree[i]
        if k == 0:
            rows.append({"node_id": ids[i], "degree": 0, "ties_among_alters": 0, "efficiency": None,
                         "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        t = ties_of(i)
        rows.append({"node_id": ids[i], "degree": k, "ties_among_alters": t, "efficiency": (k - 2.0 * t / k) / k,
                     "undefined_reason": None})
    return rows


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    egos = C.check_ego_indices(graph, ego_indices)
    active = [i for i in egos if degree[i] != 0]
    ties = dict(zip(active, X.ties_among_alters_many(adjacency, active, legacy=C.ties_among_alters)))
    return _rows(ids, degree, egos, ties.__getitem__)


def compute_chunk_v1(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    """1.0.0 reference path (Python loop C.ties_among_alters); kept for equivalence tests."""
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    return _rows(ids, degree, C.check_ego_indices(graph, ego_indices), lambda i: C.ties_among_alters(adjacency, i))


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import math

    import networkx as nx

    X.clear_cache()  # compute is finished; release the CSR before the sparse reference is built

    native = C.load_native("native_burt_constraint_methods")
    adjacency, degree = graph["adjacency"], graph["degree"]

    def sparse_expect(ref, i):
        t, k = ref.ties_among_alters(i), ref.degree(i)
        return {"ties_among_alters": t, "efficiency": (k - 2.0 * t / k) / k}

    def native_expect(i):
        return {"efficiency": float(native.efficiency_binary(C.native_ego_binary_matrix(adjacency, i)[0])[0])}

    isolates = [i for i in range(len(degree)) if degree[i] == 0]
    native_isolate_nan = True
    if isolates:
        native_isolate_nan = math.isnan(float(native.efficiency_binary(
            C.native_ego_binary_matrix(adjacency, isolates[0])[0])[0]))
    result = L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE, native_cost=L.egonet_cost,
        isolate_ok=lambda r: (r["efficiency"] is None and r["ties_among_alters"] == 0
                              and r["undefined_reason"] == "ISOLATE_UNDEFINED"),
        row_check=lambda r, i: r["degree"] == degree[i] and r["undefined_reason"] is None,
        sparse_expect=sparse_expect, native_expect=native_expect, nx_expect=None,
        extra_details={"native_isolate_is_nan": native_isolate_nan}, method="")
    nx_check = X.nx_per_ego_check(graph, rows, sample_seed=sample_seed, key="efficiency",
                                  expected=lambda G, i: nx.effective_size(G, nodes=[i])[i] / degree[i])
    result = X.merge_nx_result(
        result, nx_check, TOLERANCE,
        "scipy sparse A[N,N] tie count on every selected ego + native efficiency_binary on the binary ego "
        "network (seeded cost-capped subset) + nx.effective_size/k on each selected ego's exact induced ego network")
    return result if native_isolate_nan else {**result, "status": "FAIL"}


def estimate_work(graph: dict) -> dict:
    return X.estimate_sidecar(graph)
