"""Check the fast matrix code against slow, literal versions of the definitions on small random networks."""
from __future__ import annotations

import itertools

import networkx as nx
import numpy as np
import pytest

from patent_holes import global_measures as gm
from patent_holes.config import PAGERANK_DAMPING, SHCE_DELTA, all_windows, window_years
from patent_holes.ego_measures import ego_table, pair_table
from patent_holes.holes import hole_pairs

from .helpers import network, star


def random_graph(seed: int, n: int = 24, p: float = 0.18) -> nx.Graph:
    g = nx.gnp_random_graph(n, p, seed=seed)
    g.remove_nodes_from([v for v in list(g) if g.degree(v) == 0])
    return nx.relabel_nodes(g, {v: f"n{v:02d}" for v in g})


@pytest.fixture(params=range(4))
def graph(request: pytest.FixtureRequest) -> nx.Graph:
    return random_graph(request.param)


def test_burt_measures_match_networkx(graph: nx.Graph) -> None:
    t = ego_table(network(list(graph.edges))).set_index("node_id")
    c, es = nx.constraint(graph), nx.effective_size(graph)
    for v in graph:
        assert t.constraint[v] == pytest.approx(c[v])
        if graph.degree(v) > 1:
            assert t.effective_size[v] == pytest.approx(es[v])


def test_holes_match_literal_definition(graph: nx.Graph) -> None:
    net = network(list(graph.edges))
    t, pairs = ego_table(net).set_index("node_id"), hole_pairs(net)
    expected = {(a, c): len(set(graph[a]) & set(graph[c])) for a, c in itertools.combinations(sorted(graph), 2)
                if not graph.has_edge(a, c) and set(graph[a]) & set(graph[c])}
    assert dict(zip(zip(net.ids[pairs.a], net.ids[pairs.c]), pairs.middlemen)) == expected
    for v in graph:
        around = [n for (a, c), n in expected.items() if graph.has_edge(v, a) and graph.has_edge(v, c)]
        assert t.P[v] == len(around)
        assert t.PQ[v] == pytest.approx(sum(1 / n for n in around))
        assert t.exclusive_holes[v] == around.count(1)
    assert t.PQ.sum() == pytest.approx(len(expected))


def test_constraint_parts_add_up(graph: nx.Graph) -> None:
    t = ego_table(network(list(graph.edges)))
    assert np.allclose(t.constraint_size + t.constraint_density + t.constraint_hierarchy, t.constraint)
    assert np.allclose(t.js_term5 + t.js_term6 + t.js_term7, t.constraint_hierarchy)


def test_shce_matches_path_enumeration(graph: nx.Graph) -> None:
    net = network(list(graph.edges))
    dist = dict(nx.all_pairs_shortest_path_length(graph))
    reach = {v: sum(SHCE_DELTA ** (d - 1) for d in dist[v].values() if 2 <= d <= 10) for v in graph}
    broker = dict.fromkeys(graph, 0.0)
    for a, b in itertools.permutations(graph, 2):
        d = dist[a].get(b, 0)
        if 2 <= d <= 10:
            paths = list(nx.all_shortest_paths(graph, a, b))
            for path in paths:
                for v in path[1:-1]:
                    broker[v] += SHCE_DELTA ** (d - 1) / (d - 1) / len(paths)
    t = gm.dense_table(net.adj)
    degree = np.array([graph.degree(v) for v in net.ids])
    assert np.allclose(t["SHCE_eta0_gamma1"], degree + np.array([reach[v] for v in net.ids]))
    assert np.allclose(t["SHCE_eta0_gamma0"], degree + np.array([broker[v] for v in net.ids]))


def test_detour_quality_matches_path_search(graph: nx.Graph) -> None:
    net = network(list(graph.edges))
    got = gm.dense_table(net.adj).Q_bypass
    for i, v in enumerate(net.ids):
        rest = graph.copy()
        rest.remove_node(v)
        values = []
        for a, c in itertools.combinations(graph[v], 2):
            if not graph.has_edge(a, c):
                values.append(1 - 0.5 ** (nx.shortest_path_length(rest, a, c) - 1) if nx.has_path(rest, a, c) else 1)
        assert (np.isnan(got[i]) and not values) or got[i] == pytest.approx(np.mean(values))


def test_pagerank_maxd_and_his(graph: nx.Graph) -> None:
    net = network(list(graph.edges))
    label = gm.communities(net.adj)
    expected = nx.pagerank(graph, alpha=PAGERANK_DAMPING, tol=1e-13, max_iter=5000)
    assert np.allclose(gm.pagerank(net.adj), [expected[v] for v in net.ids], atol=1e-9)
    group = dict(zip(net.ids, label))
    assert list(gm.maxd(net.adj, label)) == [sum(group[u] != group[v] for u in graph[v]) for v in net.ids]
    score = gm.his(net.adj, label)
    assert (score >= 0).all() and (score <= 0.5).all()
    assert (gm.his(net.adj, np.zeros(len(label), int)) == 0).all()


def test_spanner_terms_match_all_subsets() -> None:
    values = np.random.default_rng(1).random((5, 4))
    got = gm._spanner_terms(values)
    for row, column in itertools.product(range(5), range(4)):
        sets = [s for size in range(2, 5) for s in itertools.combinations(range(4), size) if column in s]
        assert got[row, column] == pytest.approx(max((0.5 - 0.5 ** len(s)) * min(values[row, list(s)]) for s in sets))


def test_undefined_is_not_zero() -> None:
    t = ego_table(network([("x", "y")])).set_index("node_id")
    assert np.isnan(t.Q["x"]) and np.isnan(t.density["x"]) and t.P["x"] == 0
    assert ego_table(network(star(3))).set_index("node_id").Q["ego"] == 1


def test_node_without_contacts_is_never_a_top_broker() -> None:
    net = network([("x", "y"), ("z", "z")])
    net.adj[2, 2] = 0
    net.adj.eliminate_zeros()
    t = ego_table(net).set_index("node_id")
    assert np.isnan(t.constraint["z"]) and np.isnan(t.Q["z"])
    assert t.P["z"] == t.PQ["z"] == t.RSH["z"] == 0 and t.constraint_normalized["z"] == 1


def test_pair_similarity() -> None:
    t = pair_table(network([("x", "y")]), population=10)
    assert t.loc[0, ["Jaccard", "cosine", "inclusion_index", "association_strength"]].tolist() == [1, 1, 1, 1]
    assert t.O_over_E_independence[0] == 10


def test_windows() -> None:
    assert len(all_windows()) == 25
    assert window_years("rolling3_2016_2018") == (2016, 2017, 2018)
    for bad in ("year_2015", "rolling3_2016_2019", "decade_2016_2025"):
        with pytest.raises(ValueError):
            window_years(bad)
