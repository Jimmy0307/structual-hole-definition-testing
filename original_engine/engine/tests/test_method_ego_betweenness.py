"""Tests for the ego_betweenness plugin (Everett & Borgatti 2005, Sec. 3)."""
import pytest

from _burt_test_support import load_plugin, make_graph, random_graphs, run_all, serialize, toy

P = load_plugin("ego_betweenness")


def _vals(g):
    return [r["ego_betweenness"] for r in run_all(P, g)]


def test_hand_computed_toys():
    assert _vals(toy("star3")) == [3.0, 0.0, 0.0, 0.0]
    assert _vals(toy("triangle")) == [0.0, 0.0, 0.0]
    assert _vals(toy("path3")) == [0.0, 1.0, 0.0]
    assert _vals(toy("tri_edge_isolate")) == [0.0] * 6      # isolate and degree-1: empty sum = 0 (source Sec. 4)
    assert _vals(toy("k4")) == [0.0] * 4


def test_ego_network_truncation_differs_from_global_betweenness():
    c4 = make_graph(4, [(0, 1), (1, 2), (2, 3), (0, 3)])
    assert _vals(c4) == [1.0] * 4          # node 2 is outside ego 0's network, so 1 geodesic, not 2
    # two alters sharing one other alter: 1/(1+1)
    g = make_graph(4, [(0, 1), (0, 2), (0, 3), (1, 3), (2, 3)])
    assert _vals(g)[0] == pytest.approx(0.5, abs=1e-15)


def test_oracle_agrees_on_random_graphs():
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        assert P.oracle(g, run_all(P, g), P.PARAMETERS)["status"] == "PASS"


def test_determinism_and_corruption():
    g = list(random_graphs(5, seed=3))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    rows = run_all(P, toy("star3"))
    rows[0] = dict(rows[0], ego_betweenness=2.5)
    assert P.oracle(toy("star3"), rows, P.PARAMETERS)["status"] == "FAIL"
    with pytest.raises(ValueError):
        P.compute_chunk(toy("star3"), [0], {**P.PARAMETERS, "normalization": "size"})
