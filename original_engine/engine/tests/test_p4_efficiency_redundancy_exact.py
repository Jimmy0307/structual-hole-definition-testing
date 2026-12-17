"""P4 Lane B: exact (bit-identical) equivalence of the efficiency 1.1.0 / redundancy 1.2.0 fast path.

* exhaustive: every labelled simple graph on 0..6 nodes (33,868 graphs, 202,013 node rows) - new compute_chunk rows ==
  1.x compute_chunk_v1 rows (dict equality, floats compared with ==, None / isolate conventions included); vs
  NetworkX: degree and t (= nx.ego_graph(center=False).size()) exactly equal, the registered formula evaluated on
  NetworkX's k and t bit-identical, and |efficiency - ES/k|, |redundancy - (k - ES)| <= 1e-12 against
  nx.effective_size (NetworkX 3.6 evaluates ES in a different float order, so last-ulp differences are expected
  there - measured maximum reported in P4_EXHAUSTIVE);
* random graphs with high-degree hubs, forced tiny product blocks, chunked ego lists, uncertified adjacency fallback;
* the per-ego NetworkX oracle reference equals the 1.x shared two-hop reference value bit for bit;
* oracle still detects a corrupted row; estimate_work works on degree-only graphs.
"""
from __future__ import annotations

import itertools
import json
import math
import random

import networkx as nx
import pytest

import _sidecar_p3_support as T

EFF = T.load_plugin("efficiency")
RED = T.load_plugin("redundancy")
X = EFF.X
L = EFF.L
C = EFF.C


def _graph(n: int, edges) -> dict:
    adj = [set() for _ in range(n)]
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    adjacency = tuple(tuple(sorted(s)) for s in adj)
    return {"node_ids": tuple(f"n{i:03d}" for i in range(n)), "adjacency": adjacency,
            "degree": tuple(len(a) for a in adjacency), "node_count": n, "edge_count": len(set(edges))}


def _nx_reference(n: int, edges):
    G = nx.Graph()
    G.add_nodes_from(range(n))
    G.add_edges_from(edges)
    es = nx.effective_size(G)
    ties = {i: nx.ego_graph(G, i, center=False).size() for i in range(n)}
    return G, es, ties


def _check_graph(n: int, edges, stats: dict) -> None:
    graph = _graph(n, edges)
    egos = list(range(n))
    for plugin in (EFF, RED):
        new = plugin.compute_chunk(graph, egos, plugin.PARAMETERS)
        old = plugin.compute_chunk_v1(graph, egos, plugin.PARAMETERS)
        assert new == old
        assert json.dumps(new, sort_keys=True) == json.dumps(old, sort_keys=True)
    if n == 0:  # NetworkX refuses the null graph; both paths must return no rows
        assert EFF.compute_chunk(graph, [], EFF.PARAMETERS) == RED.compute_chunk(graph, [], RED.PARAMETERS) == []
        stats["graphs"] += 1
        return
    G, es, ties = _nx_reference(n, edges)
    eff = EFF.compute_chunk(graph, egos, EFF.PARAMETERS)
    red = RED.compute_chunk(graph, egos, RED.PARAMETERS)
    for i in range(n):
        k = G.degree(i)
        assert eff[i]["degree"] == red[i]["degree"] == k
        assert eff[i]["ties_among_alters"] == red[i]["ties_among_alters"] == ties[i]
        if k == 0:
            assert math.isnan(es[i])
            assert eff[i]["efficiency"] is None and eff[i]["undefined_reason"] == "ISOLATE_UNDEFINED"
            assert red[i]["redundancy"] == 0.0 and red[i]["boundary_convention"] == RED.ISOLATE_CONVENTION
            continue
        assert eff[i]["efficiency"] == (k - 2.0 * ties[i] / k) / k     # bit-identical on NetworkX's k, t
        assert red[i]["redundancy"] == 2.0 * ties[i] / k               # bit-identical on NetworkX's k, t
        d_eff = abs(eff[i]["efficiency"] - es[i] / k)
        d_red = abs(red[i]["redundancy"] - (k - es[i]))
        stats["max_eff_vs_nx_es_over_k"] = max(stats["max_eff_vs_nx_es_over_k"], d_eff)
        stats["max_red_vs_k_minus_es"] = max(stats["max_red_vs_k_minus_es"], d_red)
        stats["nx_last_ulp_rows"] += int(d_eff != 0.0)
        assert d_eff <= 1e-12 and d_red <= 1e-12
    stats["graphs"] += 1
    stats["rows"] += n


def test_exhaustive_all_labelled_graphs_up_to_6_nodes():
    stats = {"graphs": 0, "rows": 0, "max_eff_vs_nx_es_over_k": 0.0, "max_red_vs_k_minus_es": 0.0,
             "nx_last_ulp_rows": 0}
    for n in range(0, 7):
        pairs = list(itertools.combinations(range(n), 2))
        for mask in range(1 << len(pairs)):
            _check_graph(n, [p for b, p in enumerate(pairs) if mask >> b & 1], stats)
    assert stats["graphs"] == 1 + 1 + 2 + 8 + 64 + 1024 + 32768
    assert stats["rows"] == 202013
    print("P4_EXHAUSTIVE", json.dumps(stats))


def _hub_graph(rng: random.Random, n: int, hubs: int, p: float):
    edges = {(a, b) for a in range(n) for b in range(a + 1, n) if rng.random() < p}
    for h in range(hubs):  # hubs adjacent to most nodes
        for x in range(n):
            if x != h and rng.random() < 0.9:
                edges.add((min(h, x), max(h, x)))
    return sorted(edges)


@pytest.mark.parametrize("seed", range(24))
def test_random_graphs_with_hubs_and_tiny_blocks(seed, monkeypatch):
    rng = random.Random(1000 + seed)
    n = rng.choice((30, 80, 150, 300))
    edges = _hub_graph(rng, n, rng.choice((0, 1, 3)), rng.choice((0.01, 0.05, 0.2)))
    graph = _graph(n + 2, edges)  # two trailing isolates
    monkeypatch.setattr(X, "PRODUCT_NNZ_BUDGET", rng.choice((1, 7, 500, 10 ** 7)))
    X.clear_cache()
    egos = list(range(n + 2))
    rng.shuffle(egos)
    for plugin in (EFF, RED):
        old = plugin.compute_chunk_v1(graph, egos, plugin.PARAMETERS)
        new = []
        for start in range(0, len(egos), 37):  # chunked like the harness, arbitrary order
            new += plugin.compute_chunk(graph, egos[start:start + 37], plugin.PARAMETERS)
        assert new == old
    G, es, ties = _nx_reference(n + 2, edges)
    rows = {r["node_id"]: r for r in EFF.compute_chunk(graph, egos, EFF.PARAMETERS)}
    for i in range(n + 2):
        k = G.degree(i)
        row = rows[f"n{i:03d}"]
        assert row["ties_among_alters"] == ties[i]
        if k == 0:
            assert row["efficiency"] is None
        else:
            assert row["efficiency"] == (k - 2.0 * ties[i] / k) / k
            assert abs(row["efficiency"] - es[i] / k) <= 1e-12


def test_uncertified_adjacency_falls_back_to_legacy_loop():
    # repeated entries and list rows: the fast path must not certify, values stay those of the 1.x loop
    adjacency = ((1, 1, 2), (0, 2), (0, 1), ())
    graph = {"node_ids": ("a", "b", "c", "d"), "adjacency": adjacency, "degree": (3, 2, 2, 0)}
    assert X._build(adjacency) is None
    for plugin in (EFF, RED):
        assert plugin.compute_chunk(graph, [0, 1, 2, 3], plugin.PARAMETERS) == \
            plugin.compute_chunk_v1(graph, [0, 1, 2, 3], plugin.PARAMETERS)
    listy = [[1, 2], [0, 2], [0, 1]]
    graph = {"node_ids": ("a", "b", "c"), "adjacency": listy, "degree": (2, 2, 2)}
    assert EFF.compute_chunk(graph, [0, 1, 2], EFF.PARAMETERS) == EFF.compute_chunk_v1(graph, [0, 1, 2], EFF.PARAMETERS)
    assert X._CACHE["adjacency"] is not listy  # mutable adjacency is never cached


def test_cache_is_identity_bound_and_clearable():
    g1 = _graph(5, [(0, 1), (1, 2), (0, 2)])
    g2 = _graph(5, [(0, 1), (1, 2), (0, 2), (2, 3), (1, 3)])
    assert X.ties_among_alters_many(g1["adjacency"], [0, 1, 2]) == [1, 1, 1]
    assert X._CACHE["adjacency"] is g1["adjacency"]
    assert X.ties_among_alters_many(g2["adjacency"], [1, 2, 3]) == [2, 2, 1]
    assert X._CACHE["adjacency"] is g2["adjacency"]
    X.clear_cache()
    assert X._CACHE["adjacency"] is None and X._CACHE["state"] is None


@pytest.mark.parametrize("seed", range(6))
def test_per_ego_nx_reference_equals_shared_two_hop_reference(seed):
    rng = random.Random(seed)
    n = 60
    edges = _hub_graph(rng, n, 2, 0.08)
    graph = _graph(n, edges)
    adjacency, degree = graph["adjacency"], graph["degree"]
    egos = [i for i in range(n) if degree[i] > 0]
    shared = L.nx_reference_graph(adjacency, egos)
    for i in egos:
        assert nx.effective_size(X.nx_ego_network(adjacency, i), nodes=[i])[i] == \
            nx.effective_size(shared, nodes=[i])[i]


@pytest.mark.parametrize("plugin,key", [(EFF, "efficiency"), (RED, "redundancy")])
def test_sidecar_oracle_pass_and_detects_error(tmp_path, plugin, key):
    rng = random.Random(5)
    edges = T.random_edges(40, 0.2, rng)
    graph = T.write_undirected(tmp_path / key, 42, edges, layer="CPC_group_projection")
    assert plugin.domain_check(graph) == []
    rows = T.run_plugin(plugin, graph)
    result = plugin.oracle(graph, rows, plugin.PARAMETERS)
    assert result["status"] == "PASS", result
    assert result["details"]["networkx_checked"] > 0
    assert result["details"]["networkx_reference"] == X.NX_REFERENCE_NOTE
    assert "exact induced ego network" in result["method"]
    bad = [dict(r) for r in rows]
    target = next(r for r in bad if r["degree"] and r["degree"] <= L.NX_SIDECAR_MAX_DEGREE)
    target[key] += 1e-9
    assert plugin.oracle(graph, bad, plugin.PARAMETERS)["status"] == "FAIL"


def test_nx_check_alone_detects_error(tmp_path):
    graph = T.write_undirected(tmp_path / "nxonly", 30, T.random_edges(30, 0.3, random.Random(9)),
                               layer="CPC_group_projection")
    rows = T.run_plugin(EFF, graph)
    good = X.nx_per_ego_check(graph, rows, sample_seed=20261208, key="efficiency",
                              expected=lambda G, i: nx.effective_size(G, nodes=[i])[i] / graph["degree"][i])
    assert good["checked"] > 0 and good["max_abs_error"] == 0.0
    bad = [dict(r) for r in rows]
    next(r for r in bad if r["efficiency"] is not None)["efficiency"] += 1e-6
    worse = X.nx_per_ego_check(graph, bad, sample_seed=20261208, key="efficiency",
                               expected=lambda G, i: nx.effective_size(G, nodes=[i])[i] / graph["degree"][i])
    assert worse["max_abs_error"] > 1e-7
    merged = X.merge_nx_result({"status": "PASS", "max_abs_error": 0.0, "details": {}}, worse, 1e-12, "m")
    assert merged["status"] == "FAIL"


def test_versions_and_estimates_on_degree_only_graph():
    assert EFF.PLUGIN_VERSION == "1.1.0+v34-citation-sor" and RED.PLUGIN_VERSION == "1.2.0+v34-citation-sor"  # V3.4 R12-B2
    rng = random.Random(3)
    degree = tuple(rng.choice((0, 3, 20, 60, 400, 2000)) for _ in range(5000))
    graph = {"node_ids": tuple(f"c{i}" for i in range(5000)), "degree": degree, "node_count": 5000,
             "edge_count": sum(degree) // 2, "network_layer": "CPC_group_projection", "isolate_count": degree.count(0)}
    for plugin in (EFF, RED):
        est = plugin.estimate_work(graph)
        for key in ("work_units", "est_seconds", "est_peak_rss_bytes", "est_output_bytes"):
            assert isinstance(est[key], (int, float)) and est[key] > 0
        json.dumps(est, allow_nan=False)
        assert est["model"]["calibration"] == X.CALIBRATION_ID
