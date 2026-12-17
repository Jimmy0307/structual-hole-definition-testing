"""Plugin: local_constraint (Burt dyadic constraint c_ij, Everett & Borgatti 2020 Eq. (1)), binary one-mode.

c_ij = (p_ij + sum_{q in N(i)} p_iq p_qj)^2 for every ego-alter pair, p_ij = 1/k_i on the binary projection.
Native: closure_20261204/native_burt_constraint_methods.py::local_constraint (dyadic_constraint_components of the
E&B20 decomposition; imported from its original path after sha256 check).  The binary unit-weight specialisation and
the output schema (ego_id, alter_id, p_ij, indirect_share, c_ij) follow the accepted P0 assignee local_constraint
production run (p0_execution_unlock_20261207/src/sparse_local_constraint.py).
Unit = ordered (ego, alter) pair; an isolate ego is one placeholder row with alter_id None and c_ij None.

P3 (2026-12-08) new plugin.  Layers: the one-mode undirected sidecar projections (CPC_subclass_projection,
CPC_group_projection, inventor_projection).  assignee_projection is NOT declared: its 25 cells are ACCEPTED P0
production results and are never recomputed.
Oracle: scipy sparse (P[i]@P) c_ij on every selected ego, native local_constraint on the exact binary stub reduction
(seeded cost-capped subset), nx.local_constraint on a bounded two-hop graph.
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

METHOD_ID = "local_constraint"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "pair"
NATIVE_MODULES = ("native_burt_constraint_methods",)
NATIVE_FUNCTION = "native_burt_constraint_methods.local_constraint"
NETWORK_LAYERS = L.PROJECTION_LAYERS
DOMAIN = L.domain_block({"directed": False, "weighted": False, "requires": []}, NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ1_DYADIC_UNDIRECTED_BINARY_UNIT_WEIGHT_SPECIALIZATION",
    "tie_weight": 1.0,
    "unit": "ordered_ego_alter_pair_over_existing_edges",
    "isolate_semantics": "single_placeholder_row_undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_burt_constraint_methods.py::test_local_dyadic_constraint_components_match_direct_formula",
    "Registry scope 'Undirected one-mode graph'; binary unit-weight specialisation as in the accepted P0 assignee run. "
    "assignee_projection is ACCEPTED (P0) and not declared.",
)
OUTPUT_COLUMNS = ["unit_id", "ego_id", "alter_id", "ego_degree", "p_ij", "indirect_share", "c_ij", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        ego = ids[i]
        if degree[i] == 0:
            rows.append({"unit_id": f"{ego}|", "ego_id": ego, "alter_id": None, "ego_degree": 0, "p_ij": None,
                         "indirect_share": None, "c_ij": None, "undefined_reason": "ISOLATE_UNDEFINED_NO_ALTERS"})
            continue
        for j, direct, indirect in C.ego_dyads(adjacency, degree, i):
            rows.append({"unit_id": f"{ego}|{ids[j]}", "ego_id": ego, "alter_id": ids[j], "ego_degree": degree[i],
                         "p_ij": direct, "indirect_share": indirect, "c_ij": (direct + indirect) ** 2,
                         "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> list[dict]:
    """UNIT_LEVEL "pair": every ego's dyads at once, in ego-index order (same rows as chunked compute)."""
    return compute_chunk(graph, list(range(len(graph["node_ids"]))), parameters)


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    native = C.load_native("native_burt_constraint_methods")
    adjacency, degree = graph["adjacency"], graph["degree"]

    def native_dyadic(i):
        dyadic = native.local_constraint(L.native_binary_stub_matrix(adjacency, degree, i)[0])
        return {j: float(dyadic[0, t]) for t, j in enumerate(adjacency[i], start=1)}

    return L.dyad_oracle(graph, rows, "c_ij", sample_seed=sample_seed, tol=TOLERANCE, native_dyadic=native_dyadic,
                         native_cost=L.binary_stub_cost,
                         method="scipy sparse (P[i]@P) c_ij on every selected ego + native local_constraint on the "
                                "exact binary stub reduction (seeded subset) + nx.local_constraint (bounded two-hop graph)")


def estimate_work(graph: dict) -> dict:
    rows = 2 * graph["edge_count"] + graph.get("isolate_count", 0)
    return L.estimate(graph, compute="burt", rows=rows, row_kind="dyad")
