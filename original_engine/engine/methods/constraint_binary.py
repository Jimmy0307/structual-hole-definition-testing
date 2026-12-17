"""Plugin: constraint_binary (Burt constraint, Everett & Borgatti 2020 Eq. (1)-(2), binary undirected one-mode).

C_i = sum_{j in N(i)} (p_ij + sum_{q in N(i)} p_iq p_qj)^2, p_ij = 1/k_i on the binary projection.
Native: closure_20261204/native_burt_constraint_methods.py::constraint_binary (binary 0/1 input contract,
imported from its original path after sha256 check).  compute_chunk evaluates the same equation sparsely per ego.
Isolates: undefined (None, undefined_reason ISOLATE_UNDEFINED; the native returns NaN through E&B20).

P3 (2026-12-08) new plugin.  Layers: the one-mode undirected sidecar projections (CPC_subclass_projection,
CPC_group_projection, inventor_projection).  assignee_projection is NOT declared: the queue binds those cells to
REUSE_ACCEPTED (exact external binding to the accepted historical receipt; "Do not rerun").
Oracle: scipy sparse P = D^-1 A reference on every selected ego, native constraint_binary on the exact binary stub
reduction (seeded cost-capped subset), nx.constraint on a bounded two-hop graph; core_constraint parity is skipped
(sidecar graphs carry core_constraint None).
"""
from __future__ import annotations

import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402

METHOD_ID = "constraint_binary"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
NATIVE_MODULES = ("native_burt_constraint_methods",)
NATIVE_FUNCTION = "native_burt_constraint_methods.constraint_binary"
NETWORK_LAYERS = L.PROJECTION_LAYERS
DOMAIN = L.domain_block({"directed": False, "weighted": False, "requires": []}, NETWORK_LAYERS)
PARAMETERS = {
    "formula_version": "EVERETT_BORGATTI_2020_EQ1_EQ2_UNDIRECTED_BINARY",
    "tie_weight": 1.0,
    "isolate_semantics": "undefined_null",
}
SOURCE = C.source_block(
    METHOD_ID, NATIVE_MODULES,
    "closure_20261204/test_burt_constraint_methods.py::test_each_weight_semantics_uses_same_source_formula_without_rescaling[binary]",
    "Native input contract: binary undirected loopless one-mode projection; registry scope 'One-mode undirected "
    "projections only'.  assignee_projection cells are REUSE_ACCEPTED and are not declared here.",
)
OUTPUT_COLUMNS = ["node_id", "degree", "constraint", "undefined_reason"]
TOLERANCE = 1e-12


def domain_check(graph: dict) -> list[str]:
    return L.layer_failures(graph, DOMAIN) or C.binary_graph_failures(graph, NATIVE_MODULES)


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    adjacency, degree, ids = graph["adjacency"], graph["degree"], graph["node_ids"]
    rows = []
    for i in C.check_ego_indices(graph, ego_indices):
        if degree[i] == 0:
            rows.append({"node_id": ids[i], "degree": 0, "constraint": None, "undefined_reason": "ISOLATE_UNDEFINED"})
            continue
        rows.append({"node_id": ids[i], "degree": degree[i], "constraint": C.ego_raw_constraint(adjacency, degree, i),
                     "undefined_reason": None})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import math

    import networkx as nx

    native = C.load_native("native_burt_constraint_methods")
    adjacency, degree = graph["adjacency"], graph["degree"]

    def native_expect(i):
        return {"constraint": float(native.constraint_binary(L.native_binary_stub_matrix(adjacency, degree, i)[0])[0])}

    isolates = [i for i in range(len(degree)) if degree[i] == 0]
    native_isolate_nan = True
    if isolates:  # the native keeps isolates undefined (NaN); the plugin renders that as None
        native_isolate_nan = math.isnan(float(native.constraint_binary(
            C.native_ego_binary_matrix(adjacency, isolates[0])[0])[0]))
    result = L.node_oracle(
        graph, rows, sample_seed=sample_seed, tol=TOLERANCE, native_cost=L.binary_stub_cost,
        isolate_ok=lambda r: r["constraint"] is None and r["undefined_reason"] == "ISOLATE_UNDEFINED",
        row_check=lambda r, i: r["degree"] == degree[i] and r["undefined_reason"] is None,
        sparse_expect=lambda ref, i: {"constraint": ref.ego(i)["total"]},
        native_expect=native_expect,
        nx_expect=lambda G, i: {"constraint": nx.constraint(G, nodes=[i])[i]},
        extra_details={"native_isolate_is_nan": native_isolate_nan},
        method="scipy sparse P[i]@P on every selected ego + native constraint_binary on the exact binary stub "
               "reduction (seeded cost-capped subset) + nx.constraint on a bounded two-hop graph")
    return result if native_isolate_nan else {**result, "status": "FAIL"}


def estimate_work(graph: dict) -> dict:
    return L.estimate(graph, compute="burt", rows=len(graph["degree"]))
