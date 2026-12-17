"""Plugin: HIS (Lou & Tang 2013, "Mining Structural Hole Spanners Through Information Diffusion in Social Networks",
WWW'13, Sec. 3.1 Definition 2, Eqs. (2)-(4), Algorithm 1; PDF pp. 4-5; experimental setting PDF p. 7).

Score of node v: max_{S subset C, |S| >= 2} beta_S H(v, S) with H(v, S) = min_{C_i in S} I(v, C_i) at the fixed point
of Eq. (2) initialised by Eq. (4) (PDF p.5: "select k nodes with the highest max_{|S|>=2}{beta_S H(v,S)}").
Parameters from the source: alpha_i = 0.3, beta_S = 0.5 - 0.5^|S| (PDF p.7 "We empirically set ...").  Authority r(v)
= PageRank (PDF p.4 permits PageRank or HITS; damping 0.85 = native run_diffusion.py default).  Convergence threshold
epsilon (Algorithm 1; value not given by the source) = 1e-12 max increment, <= 10,000 iterations (native his_core.solve
defaults).  Communities C = the ANALYST-DEFINED primary Louvain partition of RESEARCHER_DECISIONS_P4 R1-Q2 point 1
(resolution 1.0, seed 20261203), explicitly NOT the original paper's community definition.

Disconnected graphs (R1-Q2 point 4): whole-graph semantics, executed per connected component with >= 2 communities
(exact decomposition); single-community components and isolates score exactly 0 by Definition 2 and carry an explicit
``his_domain_status``.  Every row carries the window's partition membership SHA-256; the oracle report carries the full
partition receipt (algorithm, library version, seed, community count, modularity, hashes) and the domain summary.
"""
from __future__ import annotations

import math
import sys
import time
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _p4_community_common as K  # noqa: E402
import _p4_community_estimate as E  # noqa: E402

METHOD_ID = "HIS"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
DOMAIN = K.domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "LOU_TANG_2013_HIS_SEC3_1_DEF2_EQ2_EQ3_EQ4_ALG1_SCORE_MAX_BETA_H",
    "alpha_i": 0.3,
    "beta_S": "0.5 - 0.5**|S| for every community subset with |S| >= 2 (all subsets, exact)",
    "parameter_source": "Lou & Tang 2013 PDF p.7: 'We empirically set alpha_i = 0.3 and beta_S = 0.5 - 0.5^|S|'",
    "score": "max over |S| >= 2 of beta_S * H(v, S) (PDF p.5)",
    "convergence": {"epsilon_max_increment": 1e-12, "max_iterations": 10000,
                    "source": "native diffusion/his_core.py::solve defaults; Algorithm 1 leaves epsilon unspecified"},
    "authority": K.PAGERANK_PARAMETERS,
    "partition": K.partition_spec(),
    "disconnected_graphs": "whole-graph semantics (all communities of the window); native solve run once per "
                           "connected component holding >= 2 communities (exact decomposition)",
    "out_of_domain_rows": "single-community components and isolates: HIS_score = 0.0 exactly by Definition 2 "
                          "(H(v,S) = 0 for every |S| >= 2), maximizing_subset_size = null, status flagged",
    "tie_rule": "binary tie as loaded by the harness (edge iff shared_patent_count >= 1 / accepted joint edge)",
}
SOURCE = K.source_block(
    METHOD_ID, "Sec. 3.1 Definition 2, Eqs. (2)-(4), Algorithm 1 (PDF pp. 4-5); Sec. 5 setting alpha/beta (PDF p. 7)",
    "his_core.solve (optimized_step / subset_terms) per component", "CALLS_NATIVE:his_core.solve",
    "Assignee and CPC projections (binary, undirected).  Louvain partition is analyst-defined (R1-Q2 point 1).")
OUTPUT_COLUMNS = ["node_id", "degree", "component_id", "component_size", "component_community_count", "community_id",
                  "pagerank_authority", "HIS_score", "maximizing_subset_size", "his_domain_status", "partition_sha256"]
TOLERANCE = 1e-10            # HIS score, independent recomputation (stated before any real-data run)
PAGERANK_TOLERANCE = 1e-11   # native run_diffusion.pagerank's own NetworkX parity bound

_CACHE: dict = {}


def domain_check(graph: dict) -> list[str]:
    return K.domain_failures(graph, DOMAIN)


def _global(graph: dict) -> dict:
    key = id(graph["adjacency"])
    hit = _CACHE.get("entry")
    if hit is not None and hit[0] == key and hit[1] is graph["adjacency"]:
        return hit[2]
    native = K.load_native("his_core")
    A = K.csr(graph)
    labels, receipt = K.louvain_partition(graph, PARAMETERS["partition"])
    authority, pr_info = K.pagerank_port(A)
    his = K.his_whole_graph(A, labels, authority, native.solve, alpha=PARAMETERS["alpha_i"],
                            tolerance=PARAMETERS["convergence"]["epsilon_max_increment"],
                            max_iterations=PARAMETERS["convergence"]["max_iterations"])
    result = {"labels": labels, "receipt": receipt, "authority": authority, "pagerank": pr_info, **his}
    _CACHE["entry"] = (key, graph["adjacency"], result)
    return result


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    egos = C.check_ego_indices(graph, ego_indices)
    g = _global(graph)
    ids, deg = graph["node_ids"], graph["degree"]
    sha = g["receipt"]["membership_sha256"]
    rows = []
    for i in egos:
        c = int(g["comp"][i])
        computed = g["status"][i] == 3
        rows.append({"node_id": ids[i], "degree": int(deg[i]), "component_id": c,
                     "component_size": int(g["comp_sizes"][c]), "component_community_count": int(g["per_comm"][c]),
                     "community_id": int(g["labels"][i]), "pagerank_authority": float(g["authority"][i]),
                     "HIS_score": float(g["score"][i]),
                     "maximizing_subset_size": int(g["best"][i]) if computed else None,
                     "his_domain_status": K.STATUS_TEXT[int(g["status"][i])], "partition_sha256": sha})
    return rows


def graph_level(graph: dict, parameters: dict) -> None:
    return None


def _status_ok(row: dict, comp_size: int, comps: int) -> bool:
    if comps >= 2:
        return row["his_domain_status"] == K.HIS_STATUS_COMPUTED and isinstance(row["maximizing_subset_size"], int)
    expected = K.HIS_STATUS_ISOLATE if comp_size == 1 else K.HIS_STATUS_SINGLE
    return row["his_domain_status"] == expected and row["HIS_score"] == 0.0 and row["maximizing_subset_size"] is None


def _check_partition(graph: dict, by_index: dict) -> tuple[dict, list[str], object]:
    import numpy as np

    labels, receipt = K.louvain_partition(graph, PARAMETERS["partition"])
    bad = []
    rows_labels = np.array([by_index[i]["community_id"] for i in range(len(labels))], dtype=np.int64)
    if not np.array_equal(rows_labels, labels.astype(np.int64)):
        bad.append("PARTITION_NOT_REPRODUCED")
    if any(by_index[i]["partition_sha256"] != receipt["membership_sha256"] for i in by_index):
        bad.append("PARTITION_SHA256_MISMATCH")
    return receipt, bad, labels


def _pagerank_error(graph: dict, by_index: dict):
    import networkx as nx
    import numpy as np

    ref = nx.pagerank(K.nx_graph(graph), alpha=0.85, tol=1e-15, max_iter=10000, weight=None)
    n = len(graph["node_ids"])
    nx_pr = np.array([ref[i] for i in range(n)])
    rows_pr = np.array([by_index[i]["pagerank_authority"] for i in range(n)])
    return float(np.max(np.abs(rows_pr - nx_pr))) if n else 0.0, nx_pr


def _his_errors(A, labels, nx_pr, by_index: dict) -> tuple[float, dict]:
    """Independent HIS per component (literal enumeration when small, independent vectorised kernel otherwise)."""
    import numpy as np

    comp, comp_sizes = K.components(A)
    K.community_component_check(labels, comp)
    per = K.per_component_communities(labels, comp, comp_sizes.size)
    err, lit, ind, status_bad = 0.0, 0, 0, 0
    for i in by_index:
        status_bad += int(not _status_ok(by_index[i], int(comp_sizes[comp[i]]), int(per[comp[i]])))
    for cid, idx in K.component_blocks(comp, comp_sizes, per):
        sub = A[idx][:, idx].tocsr()
        member = K.local_membership(labels[idx])
        l = member.shape[1]
        if l <= 8 and idx.size * (2 ** l) <= 2_000_000:
            _, ref = K.literal_his(sub, member, nx_pr[idx], eps=0.0)
            lit += idx.size
        else:
            _, ref = K.independent_his(sub, member, nx_pr[idx])
            ind += idx.size
        got = np.array([by_index[int(i)]["HIS_score"] for i in idx])
        err = max(err, float(np.max(np.abs(got - ref))))
    return err, {"nodes_literal_enumeration": lit, "nodes_independent_kernel": ind,
                 "domain_status_failures": status_bad}


def _coarsened_native_check(A, labels, authority) -> dict:
    """Pilot-style check of the NATIVE kernel on the real topology: largest multi-community component, communities
    folded modulo 6 into supercommunities; native solve vs literal enumeration on the same problem."""
    import numpy as np

    comp, comp_sizes = K.components(A)
    per = K.per_component_communities(labels, comp, comp_sizes.size)
    blocks = K.component_blocks(comp, comp_sizes, per)
    if not blocks:
        return {"status": "NOT_APPLICABLE_NO_MULTI_COMMUNITY_COMPONENT", "max_abs_error": 0.0}
    cid, idx = max(blocks, key=lambda b: b[1].size)
    if idx.size > 5000:
        return {"status": "SKIPPED_COMPONENT_ABOVE_5000_NODES", "component_nodes": int(idx.size), "max_abs_error": 0.0}
    sub = A[idx][:, idx].tocsr()
    folded = K.local_membership(np.unique(labels[idx], return_inverse=True)[1] % 6)
    native = K.load_native("his_core")
    _, s_native, _, _, _, _ = native.solve(sub, folded, authority[idx])
    _, s_lit = K.literal_his(sub, folded, authority[idx], eps=0.0)
    return {"status": "PASS_CHECKED", "component": cid, "component_nodes": int(idx.size),
            "supercommunities": int(folded.shape[1]), "max_abs_error": float(np.max(np.abs(s_native - s_lit)))}


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    t0 = time.perf_counter()
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)
    if not coverage_ok:
        return C.oracle_result(False, len(by_index), math.inf, TOLERANCE, "coverage", {"row_coverage_ok": False})
    receipt, partition_bad, labels = _check_partition(graph, by_index)
    A = K.csr(graph)
    pr_err, nx_pr = _pagerank_error(graph, by_index)
    his_err, his_details = _his_errors(A, labels, nx_pr, by_index)
    coarse = _coarsened_native_check(A, labels, nx_pr)
    comp, comp_sizes = K.components(A)
    max_err = max(pr_err, his_err, coarse["max_abs_error"])
    ok = (not partition_bad and pr_err <= PAGERANK_TOLERANCE and his_err <= TOLERANCE
          and coarse["max_abs_error"] <= TOLERANCE and his_details["domain_status_failures"] == 0)
    g = _CACHE.get("entry")
    conv = K.convergence_summary(g[2]["convergence"]) if g and g[1] is graph["adjacency"] else "NOT_CACHED"
    return C.oracle_result(ok, len(rows), max_err, TOLERANCE,
                           "partition reproduced + validity; NetworkX PageRank parity; HIS recomputed independently "
                           "(literal Algorithm 1 subset enumeration for components with <= 8 communities, independent "
                           "vectorised kernel otherwise) from the NetworkX authority; native kernel vs literal on the "
                           "largest component folded to 6 supercommunities", {
                               "layer": L_layer(graph), "partition_receipt": receipt,
                               "partition_failures": partition_bad, "pagerank_max_abs_error": pr_err,
                               "pagerank_tolerance": PAGERANK_TOLERANCE, "his_max_abs_error": his_err,
                               **his_details, "coarsened_native_check": coarse,
                               "domain_summary": K.domain_summary(labels, comp, comp_sizes),
                               "his_convergence": conv, "oracle_seconds": time.perf_counter() - t0})


def L_layer(graph: dict) -> str:  # noqa: N802  (kept short for the details block)
    return graph.get("network_layer") or "assignee_projection"


def estimate_work(graph: dict) -> dict:
    return E.estimate(graph, METHOD_ID)
