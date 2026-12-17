"""Plugin: shortest_bypass_rho (Borgatti & Everett 2026 "Beyond Constraint", App. B "Shortest-bypass quality",
PDF pp. 25-26; Sec. 5.2 aggregation PDF p. 19).  RESEARCHER_DECISIONS_P4.md R1-Q4 (Option 1).

  q_ab = 1 - rho^(d_ab - 1), 0 < rho < 1, d_ab = shortest ego-avoiding bypass between alters a, b (whole window graph
  with ego deleted); q_ab = 1 if no bypass exists ("If i and j are disconnected without ego, the quality score is 1").
  Q = mean of q over ego's brokered pairs (Sec. 5.2), PQ = sum; Q undefined at P = 0, PQ = 0 (empty sum).
  rho = 0.5 for every network x window (R1-Q4 primary benchmark; analyst-chosen per BCON26 p. 26 "rho is a constant
  chosen by the analyst"; NOT a fixed parameter of the paper).  rho in {0.25, 0.75} is future sensitivity, not built.

Native: revision_20261203/bypass_exclusivity.py::score (sha256 5529c12c...): BFS in G - ego per alter, histogram of
bypass distances, value = sum(n*(1-rho**(d-1) if d is not None else 1)).  compute_chunk evaluates the SAME histogram
with an exact faster algorithm (d = 2 iff a second common neighbour exists; otherwise scipy csgraph BFS on the ego's
component without ego) and the native value expression; with rho = 0.5 every term is an exact binary fraction, so
values are bit-identical to the native (tests: exhaustive small graphs; oracle: native score on a seeded subset).
Oracle: independent level-synchronous sparse reachability on G - ego for the selected egos (exact histogram equality),
native bypass_exclusivity.score parity (exact) and NetworkX shortest_path_length (exact) on seeded subsets.
Binary undirected one-mode layers only.  Eligibility only through a P4 candidate addendum after independent audit.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
if _HERE not in sys.path:
    sys.path.append(_HERE)
import _burt_eb20_common as C  # noqa: E402
import _layer_sidecar_p3 as L  # noqa: E402
import _p4_pathfam_common as K  # noqa: E402
import _p4_pathfam_estimate as E  # noqa: E402
import _p4_pathfam_paths as PP  # noqa: E402

METHOD_ID = "shortest_bypass_rho"
PLUGIN_VERSION = "1.0.0+v34-citation-sor"
UNIT_LEVEL = "node"
NATIVES = ("bypass_exclusivity",)
DOMAIN = K.domain()
# V3.4 CANDIDATE (RESEARCHER_DECISIONS_P4.md R12-B2 / OQ-V34-07): the R1 citation S_OR projection (binary, undirected; bound to queue layer
# citation_directed by INPUT_LAYER_BINDINGS_P4_V3_4.csv) is added to the declared layers; compute path unchanged.
DOMAIN = {**DOMAIN, "network_layers": [*DOMAIN["network_layers"], "citation_undirected__R1_sym_binary_or"]}
PARAMETERS = {
    "formula_version": "BCON26_APPB_SHORTEST_BYPASS_Q_EQ_1_MINUS_RHO_POW_D_MINUS_1",
    "rho": 0.5,
    "rho_role": "PRIMARY_BENCHMARK_ANALYST_DEFINED_R1Q4 (not a fixed parameter of the source)",
    "no_bypass_quality": 1.0,
    "distance": "unweighted shortest path between the two alters in the whole window graph with ego deleted",
    "aggregation": "Q = mean of q over brokered pairs (BCON26 Sec. 5.2); PQ = sum of q; Q undefined at P = 0",
    "tie_rule": "binary_edge_iff_shared_patent_count_ge_1",
}
SOURCE = K.source_block(
    METHOD_ID, NATIVES, "BCON26_shortest_bypass",
    "App. B 'Shortest-bypass quality' (PDF pp. 25-26); Sec. 5.2 (PDF p. 19) Q = mean of q_ij", K.BCON26_PDF,
    "R1-Q4", "bypass_exclusivity.score(g, ego)['PQ_bypass_rho_0.5'], ['Q_bypass_rho_0.5']",
    "EXACT_ALGORITHMIC_EQUIVALENT:_p4_pathfam_paths.bypass_histogram + native value expression; native executed in oracle",
    "Binary one-mode layers; rho = 0.5 only (R1-Q4); rho 0.25/0.75 not built.")
OUTPUT_COLUMNS = ["node_id", "degree", "P", "bypass_reachable_pairs", "bypass_disconnected_pairs",
                  "bypass_distance_histogram", "PQ_bypass", "Q_bypass", "undefined_reason"]
TOLERANCE = 0.0
NATIVE_PARITY_SECONDS = 30.0
NATIVE_PARITY_MAX_DEGREE = 120
NX_SECONDS = 20.0
REFERENCE_BATCH = 128


def domain_check(graph: dict) -> list[str]:
    failures = K.domain_failures(graph, DOMAIN, NATIVES)
    if not failures and not 0.0 < PARAMETERS["rho"] < 1.0:
        failures.append("PARAMETER_RHO_OUTSIDE_OPEN_UNIT_INTERVAL")
    return failures


def compute_chunk(graph: dict, ego_indices: list[int], parameters: dict) -> list[dict]:
    C.check_parameters(parameters, PARAMETERS)
    failures = K.native_failures(NATIVES)  # hash gate on every call path
    if failures:
        raise ImportError(";".join(failures))
    rho = PARAMETERS["rho"]
    return [PP.bypass_row(graph, i, rho) for i in C.check_ego_indices(graph, ego_indices)]


def graph_level(graph: dict, parameters: dict) -> None:
    return None


# --------------------------------------------------------------------------------------------------- oracle

def reference_histogram(graph: dict, i: int) -> dict:
    """Independent: brokered pairs from the adjacency sets; distances by level-synchronous reachability
    (boolean frontier x sparse adjacency products) on G minus ego, for ALL brokered pairs (no c >= 2 shortcut)."""
    import numpy as np

    g = K.set_graph(graph)
    alters = sorted(g[i])
    pairs = [(a, b) for x, a in enumerate(alters) for b in alters[x + 1:] if b not in g[a]]
    hist: dict = {}
    if not pairs:
        return hist
    A = K.csr(graph)
    _, labels, members = K.components(graph)
    comp = members[labels[i]]
    keep = comp[comp != i]
    local = {int(v): t for t, v in enumerate(keep.tolist())}
    Ac = A[keep][:, keep].tocsr()
    by_src: dict[int, list[int]] = {}
    for a, b in pairs:
        by_src.setdefault(a, []).append(b)
    sources = sorted(by_src)
    for s0 in range(0, len(sources), REFERENCE_BATCH):
        batch = sources[s0:s0 + REFERENCE_BATCH]
        B = len(batch)
        seen = np.zeros((B, Ac.shape[0]), dtype=bool)
        dist = np.full((B, Ac.shape[0]), -1, dtype=np.int32)
        front = np.zeros((B, Ac.shape[0]), dtype=np.float64)
        for r, a in enumerate(batch):
            seen[r, local[a]] = True
            dist[r, local[a]] = 0
            front[r, local[a]] = 1.0
        d = 0
        while front.any():
            d += 1
            reach = np.asarray(Ac.dot(front.T)).T > 0
            new = reach & ~seen
            seen |= new
            dist[new] = d
            front = new.astype(np.float64)
        for r, a in enumerate(batch):
            for b in by_src[a]:
                value = int(dist[r, local[b]])
                key = None if value < 0 else value
                hist[key] = hist.get(key, 0) + 1
    return hist


def oracle(graph: dict, rows: list[dict], parameters: dict, *, sample_seed: int = 20261208) -> dict:
    import json
    import random

    import networkx as nx

    rho = PARAMETERS["rho"]
    degree = graph["degree"]
    by_index = C.index_rows(graph, rows, "node_id")
    coverage_ok = len(by_index) == len(degree) and all(by_index[i]["degree"] == degree[i] for i in by_index)
    egos, isolates, selection = C.select_oracle_egos(graph, list(by_index), sample_seed)
    isolate_bad = sum(0 if (by_index[i]["P"] == 0 and by_index[i]["Q_bypass"] is None and by_index[i]["PQ_bypass"] == 0.0)
                      else 1 for i in isolates)
    mismatches, max_err = 0, 0.0
    for i in egos:
        hist = reference_histogram(graph, i)
        row = by_index[i]
        P = sum(hist.values())
        value = PP.bypass_value(hist, rho)
        expected_q = value / P if P else None
        ok = (row["P"] == P and json.loads(row["bypass_distance_histogram"]) == json.loads(PP.hist_json(hist))
              and row["bypass_disconnected_pairs"] == hist.get(None, 0))
        err = max(C.abs_err(row["PQ_bypass"], value), C.abs_err(row["Q_bypass"], expected_q))
        max_err = max(max_err, err)
        mismatches += int(not ok)
    # native score parity (exact), seeded subset of low-degree egos + isolates, 30 s budget
    native = K.load_native("bypass_exclusivity")
    g = K.set_graph(graph)
    pool = [i for i in egos if degree[i] <= NATIVE_PARITY_MAX_DEGREE]
    random.Random(sample_seed + 47).shuffle(pool)
    t0, native_checked, native_bad = time.perf_counter(), 0, 0
    for i in pool + isolates[:3]:
        if time.perf_counter() - t0 > NATIVE_PARITY_SECONDS:
            break
        r, _ = native.score(g, i)
        row = by_index[i]
        native_bad += int(not (row["P"] == r["P"] and row["PQ_bypass"] == r["PQ_bypass_rho_0.5"]
                               and row["Q_bypass"] == r["Q_bypass_rho_0.5"]
                               and row["bypass_disconnected_pairs"] == r["disconnected_gaps"]
                               and row["bypass_reachable_pairs"] == r["reachable_gaps"]))
        native_checked += 1
    # NetworkX shortest_path_length on G - ego (ego-filtered view), seeded subset, 20 s budget
    _, labels, members = K.components(graph)
    random.Random(sample_seed + 53).shuffle(pool)
    t0, nx_checked, nx_bad = time.perf_counter(), 0, 0
    for i in pool:
        if time.perf_counter() - t0 > NX_SECONDS:
            break
        comp = [int(v) for v in members[labels[i]]]
        G = nx.Graph()
        G.add_nodes_from(comp)
        G.add_edges_from((v, x) for v in comp for x in graph["adjacency"][v] if v < x)
        U = nx.subgraph_view(G, filter_node=lambda v, ego=i: v != ego)
        hist: dict = {}
        alters = sorted(g[i])
        for x, a in enumerate(alters):
            for b in alters[x + 1:]:
                if b in g[a]:
                    continue
                try:
                    d = nx.shortest_path_length(U, a, b)
                except nx.NetworkXNoPath:
                    d = None
                hist[d] = hist.get(d, 0) + 1
        nx_bad += int(json.loads(by_index[i]["bypass_distance_histogram"]) != json.loads(PP.hist_json(hist)))
        nx_checked += 1
    ok = (coverage_ok and isolate_bad == 0 and mismatches == 0 and max_err <= TOLERANCE and native_bad == 0
          and native_checked > 0 and nx_bad == 0 and (nx_checked > 0 or not pool))
    return C.oracle_result(ok, len(egos) + len(isolates), max_err, TOLERANCE,
                           "independent sparse level-synchronous reachability on G - ego (all brokered pairs, exact "
                           "histogram + value) on the selected egos + native bypass_exclusivity.score exact parity + "
                           "NetworkX shortest_path_length on seeded subsets", {
                               "selection": selection, "layer": L.graph_layer(graph), "reference_checked": len(egos),
                               "reference_histogram_mismatches": int(mismatches), "isolates_checked": len(isolates),
                               "isolate_convention_failures": int(isolate_bad), "row_coverage_and_degree_ok": bool(coverage_ok),
                               "native_parity_checked": native_checked, "native_parity_exact_mismatches": native_bad,
                               "networkx_checked": nx_checked, "networkx_mismatches": nx_bad,
                               "rho": rho, "parameter_sha256": K.canonical_sha256(PARAMETERS),
                               "network_fingerprint_sha256": graph.get("network_fingerprint_sha256")})


def estimate_work(graph: dict) -> dict:
    return E.estimate(graph, METHOD_ID)
