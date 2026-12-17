"""Plugin: MaxD_objective_restricted -- RESTRICTED Lou & Tang (2013) Eq. (7) EVALUATOR ONLY (Sec. 3.2, Definitions 3-4,
PDF p.5): Q(V_SH, C) = MC(G, C) - MC(G minus V_SH, C) for a SUPPLIED deletion set V_SH, on a simple unit-weight
undirected graph with a disjoint exhaustive partition, where MC equals the number of cross-community edges
(registry receipt MAXD-EQ7-RESTRICTED-ORACLE-20261207, 3,072 exhaustive comparisons).

THIS IS NOT the full MaxD model, NOT a top-k optimizer and NOT a reproduction of Algorithm 2 (MaxD-AL1 / MaxD-AL2);
it selects nothing.  Partition: the analyst-defined primary Louvain partition of RESEARCHER_DECISIONS_P4 R1-Q2 point 2
(whole window graph, A7-H1).  Deletion set: ANALYST_DEFINED_DELETION_SET_K1 -- V_SH = {v} for every node v (k = 1),
accepted by the researcher in RESEARCHER_DECISIONS_P4 round 5 item A2 ("deletion_set={v}, k=1 ... only restricted
Eq.7, not called full MaxD").  The native ``maxd_partition_objective`` is called once per node.

Staging copy (p4_staging_v3_2/community/methods); the target path after promotion is methods/MaxD_objective_restricted.py.
Helpers are resolved from the sibling ``methods`` directory of the supervisor root in either location.
"""
from __future__ import annotations

import math
import sys
import time
from collections import Counter
from pathlib import Path


def _methods_dir() -> str:
    here = Path(__file__).resolve().parent
    if (here / "_p4_community_common.py").is_file():
        return str(here)
    for parent in here.parents:
        if (parent / "methods" / "_p4_community_common.py").is_file():
            return str(parent / "methods")
    raise ImportError("P4_COMMUNITY_HELPERS_NOT_FOUND")


_HERE = _methods_dir()
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p4_community_common as K  # noqa: E402
import _p4_community_estimate as E  # noqa: E402

METHOD_ID = "MaxD_objective_restricted"
PLUGIN_VERSION = "1.1.0"
UNIT_LEVEL = "node"
DOMAIN = K.domain()
DELETION_SET_LABEL = "ANALYST_DEFINED_DELETION_SET_K1"
PARAMETERS = {
    "formula_version": "LOU_TANG_2013_EQ7_RESTRICTED_EVALUATOR_DISJOINT_EXHAUSTIVE_UNIT_UNDIRECTED",
    "scope_disclaimer": "restricted Eq.7 evaluator only; NOT full MaxD, NOT a top-k optimizer, NOT Algorithm 2 "
                        "(MaxD-AL1/AL2) reproduction; no V_SH is selected or optimised",
    "evaluator": "native diffusion/his_core.py::maxd_partition_objective(edges, partition, removed)",
    "deletion_set_label": DELETION_SET_LABEL,
    "deletion_set_family": "V_SH = {v} for every node v (|V_SH| = k = 1)",
    "deletion_set_decision": "RESEARCHER_DECISIONS_P4 round 5 A2 (accepts deletion_set={v}, k=1)",
    "partition": K.partition_spec(),
    "edge_weights": "unit (binary tie)",
    "graph_scope": "whole window graph (A7-H1; Eq.7 restricted identity holds on disconnected graphs; isolates Q = 0)",
}
SOURCE = K.source_block(
    METHOD_ID, "Sec. 3.2 Definitions 3-4, Eq. (7) (PDF p. 5); restricted scope per FORMULA_SOURCE_ADDENDUM_MAXD_EQ7",
    "his_core.maxd_partition_objective", "CALLS_NATIVE:his_core.maxd_partition_objective",
    f"Restricted evaluator; deletion set {DELETION_SET_LABEL} (researcher decision A2).")
OUTPUT_COLUMNS = ["node_id", "degree", "component_id", "community_id", "MC_before", "MC_after_deletion",
                  "Q_decrease", "deletion_set_label", "partition_sha256"]
TOLERANCE = 0.0

_CACHE: dict = {}


def domain_check(graph: dict) -> list[str]:
    return K.domain_failures(graph, DOMAIN)


def _global(graph: dict) -> dict:
    key = id(graph["adjacency"])
    hit = _CACHE.get("entry")
    if hit is not None and hit[0] == key and hit[1] is graph["adjacency"]:
        return hit[2]
    A = K.csr(graph)
    labels, receipt = K.louvain_partition(graph, PARAMETERS["partition"])
    comp, _ = K.components(A)
    K.community_component_check(labels, comp)
    result = {"labels": labels, "receipt": receipt, "edges": K.upper_edges(A), "comp": comp}
    _CACHE["entry"] = (key, graph["adjacency"], result)
    return result


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    egos = C.check_ego_indices(graph, ego_indices)
    native = K.load_native("his_core")
    g = _global(graph)
    ids, deg = graph["node_ids"], graph["degree"]
    rows = []
    for i in egos:
        before, after, q = native.maxd_partition_objective(g["edges"], g["labels"], [i])
        rows.append({"node_id": ids[i], "degree": int(deg[i]), "component_id": int(g["comp"][i]),
                     "community_id": int(g["labels"][i]), "MC_before": int(before), "MC_after_deletion": int(after),
                     "Q_decrease": int(q), "deletion_set_label": DELETION_SET_LABEL,
                     "partition_sha256": g["receipt"]["membership_sha256"]})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    """Independent pure-Python recount on the node-id edge pairs (no numpy, no his_core): cross-community edge set,
    MC = |cross|, Q({v}) = cross edges incident to v, MC_after = MC - Q; partition reproduced and hash-checked;
    deletion-set label checked on every row."""
    t0 = time.perf_counter()
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    if not (len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)):
        return C.oracle_result(False, len(by_index), math.inf, TOLERANCE, "coverage", {"row_coverage_ok": False})
    labels, receipt = K.louvain_partition(graph, PARAMETERS["partition"])
    ids = graph["node_ids"]
    community = {ids[i]: int(labels[i]) for i in range(len(ids))}
    cross = [(u, v) for u, v in graph["edge_pairs"] if community[u] != community[v]]
    incident = Counter()
    for u, v in cross:
        incident[u] += 1
        incident[v] += 1
    mc = len(cross)
    bad = 0
    for i, row in by_index.items():
        node = ids[i]
        expect = (community[node], mc, mc - incident[node], incident[node], DELETION_SET_LABEL,
                  receipt["membership_sha256"])
        got = (row["community_id"], row["MC_before"], row["MC_after_deletion"], row["Q_decrease"],
               row["deletion_set_label"], row["partition_sha256"])
        bad += int(expect != got)
    A = K.csr(graph)
    comp, comp_sizes = K.components(A)
    ok = bad == 0
    return C.oracle_result(ok, len(rows), 0.0 if ok else 1.0, TOLERANCE,
                           "independent pure-Python cross-edge recount on node-id edge pairs + partition reproduction "
                           "(exact integer equality on every row)", {
                               "row_mismatches": bad, "cross_community_edges": mc,
                               "deletion_set_label": DELETION_SET_LABEL, "partition_receipt": receipt,
                               "domain_summary": K.domain_summary(labels, comp, comp_sizes),
                               "oracle_seconds": time.perf_counter() - t0})


def estimate_work(graph: dict) -> dict:
    return E.estimate(graph, METHOD_ID)
