"""P4 lane pathfam: shortest_bypass_rho (BCON26 App. B, PDF pp. 25-26; R1-Q4: rho = 0.5).

Parity stated in advance: EXACT (bit) equality with the native bypass_exclusivity.score for rho = 0.5 (every term
n * (1 - 0.5^(d-1)) is an exact binary fraction) and exact histogram equality with NetworkX shortest paths.
"""
from __future__ import annotations

import json
import random

import networkx as nx
import pytest

import _p4_pathfam_testutil as U

M = U.mod("shortest_bypass_rho")
K = U.mod("_p4_pathfam_common")
PP = U.mod("_p4_pathfam_paths")
NATIVE = K.load_native("bypass_exclusivity")


def _check_against_native(adj: dict) -> None:
    graph = U.one_mode_graph(adj)
    rows = U.rows_all(M, graph)
    sets = [set(adj[i]) for i in range(len(adj))]
    for i, row in enumerate(rows):
        ref, hist = NATIVE.score(sets, i)
        assert row["P"] == ref["P"]
        assert row["PQ_bypass"] == ref["PQ_bypass_rho_0.5"]          # bit-exact
        assert row["Q_bypass"] == ref["Q_bypass_rho_0.5"]
        assert row["bypass_disconnected_pairs"] == ref["disconnected_gaps"]
        assert row["bypass_reachable_pairs"] == ref["reachable_gaps"]
        assert json.loads(row["bypass_distance_histogram"]) == {("inf" if d is None else str(d)): v for d, v in hist.items()}
        assert (row["undefined_reason"] is None) == (ref["P"] > 0)


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_exhaustive_small_graphs_bit_exact_native(n):
    for adj in U.all_graphs(n):
        _check_against_native(adj)


def test_random_graphs_native_and_networkx():
    rng = random.Random(20261209)
    for _ in range(60):
        n = rng.randint(6, 18)
        adj = U.random_adj(n, rng.choice([0.1, 0.2, 0.35, 0.6]), rng)
        _check_against_native(adj)
        graph = U.one_mode_graph(adj)
        G = nx.Graph()
        G.add_nodes_from(range(n))
        G.add_edges_from((a, b) for a in adj for b in adj[a] if a < b)
        for i in range(n):
            U_ = nx.subgraph_view(G, filter_node=lambda v, ego=i: v != ego)
            hist = {}
            alters = sorted(adj[i])
            for x, a in enumerate(alters):
                for b in alters[x + 1:]:
                    if b in adj[a]:
                        continue
                    try:
                        d = nx.shortest_path_length(U_, a, b)
                    except nx.NetworkXNoPath:
                        d = None
                    hist[d] = hist.get(d, 0) + 1
            assert PP.bypass_histogram(graph, i) == hist


def test_source_text_examples_distance_two_three_and_disconnected():
    # ego 0 with alters 1, 2 (not adjacent).  BCON26 p. 26: distance two -> 1 - rho; three -> 1 - rho^2; none -> 1.
    rho = 0.5
    two = U.one_mode_graph(U.from_edges(4, [(0, 1), (0, 2), (1, 3), (2, 3)]))
    three = U.one_mode_graph(U.from_edges(5, [(0, 1), (0, 2), (1, 3), (3, 4), (4, 2)]))
    none = U.one_mode_graph(U.from_edges(3, [(0, 1), (0, 2)]))
    assert U.rows_all(M, two)[0]["PQ_bypass"] == 1 - rho
    assert U.rows_all(M, three)[0]["PQ_bypass"] == 1 - rho ** 2
    row = U.rows_all(M, none)[0]
    assert row["PQ_bypass"] == 1.0 and row["Q_bypass"] == 1.0 and row["bypass_disconnected_pairs"] == 1
    # five competing brokers at distance two still give 1 - rho (shortest path only; BCON26 p. 26)
    five = U.one_mode_graph(U.from_edges(8, [(0, 1), (0, 2)] + [(b, x) for b in range(3, 8) for x in (1, 2)]))
    assert U.rows_all(M, five)[0]["PQ_bypass"] == 1 - rho


def test_edge_cases_isolates_degree_lt_2_complete_empty():
    empty = U.one_mode_graph({v: set() for v in range(4)})
    for row in U.rows_all(M, empty):
        assert row["P"] == 0 and row["PQ_bypass"] == 0.0 and row["Q_bypass"] is None
        assert row["undefined_reason"] == "P_ZERO_NO_BROKERED_PAIRS"
    pendant = U.one_mode_graph(U.from_edges(3, [(0, 1)]))
    assert [r["P"] for r in U.rows_all(M, pendant)] == [0, 0, 0]
    complete = U.one_mode_graph(U.from_edges(4, [(a, b) for a in range(4) for b in range(a + 1, 4)]))
    assert all(r["P"] == 0 and r["Q_bypass"] is None for r in U.rows_all(M, complete))


def test_parameters_frozen_and_rho_open_interval():
    assert M.PARAMETERS["rho"] == 0.5 and 0 < M.PARAMETERS["rho"] < 1
    graph = U.one_mode_graph(U.from_edges(3, [(0, 1), (0, 2)]))
    with pytest.raises(ValueError, match="PARAMETER_MISMATCH"):
        M.compute_chunk(graph, [0], {**M.PARAMETERS, "rho": 0.25})


def test_harness_interface_and_layer_domain():
    import shb_plugin as plug

    module = U.load_via_harness("shortest_bypass_rho")
    assert plug.declared_layers(module) == [*K.LAYERS, "citation_undirected__R1_sym_binary_or"]  # V3.4 R12-B2
    assert plug.declared_graph_type(module) == "one_mode_undirected"
    for layer in ("inventor_projection", "citation_directed", "CPC_patent_incidence", "assignee_patent_incidence"):
        assert plug.layer_domain_block(module, layer, "one_mode_undirected") is not None
    graph = U.one_mode_graph(U.random_adj(12, 0.4, random.Random(1)))
    est = plug.validated_estimate(module, graph)
    assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 0
    for path, sha in module.SOURCE["native_code_sha256"].items():
        assert K.sha256_file(path) == sha


def test_domain_rejects_weighted_directed_or_asymmetric_graphs():
    graph = U.one_mode_graph(U.from_edges(3, [(0, 1), (0, 2)]))
    assert M.domain_check({**graph, "weights": [1.0]})
    assert M.domain_check({**graph, "network_layer": "inventor_projection"})
    bad = dict(graph)
    bad["adjacency"] = ((1, 2), (), (0,))
    assert M.domain_check(bad)


def test_oracle_passes_on_synthetic_sidecar_and_detects_corruption(tmp_path):
    rng = random.Random(7)
    adj = U.random_adj(30, 0.15, rng)
    graph = U.sidecar_one_mode(tmp_path / "net", adj)
    rows = U.rows_all(M, graph)
    assert M.domain_check(graph) == []
    assert M.oracle(graph, rows, M.PARAMETERS)["status"] == "PASS"
    i = next(t for t, r in enumerate(rows) if r["P"] > 0)
    bad = [dict(r) for r in rows]
    bad[i]["PQ_bypass"] += 0.25
    assert M.oracle(graph, bad, M.PARAMETERS)["status"] == "FAIL"
