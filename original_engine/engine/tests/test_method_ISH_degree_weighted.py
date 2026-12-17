"""Tests for the ISH_degree_weighted plugin (Yu et al. 2017, Defs. 1-4, Eqs. (2)-(3))."""
import pytest

from _burt_test_support import load_plugin, make_graph, random_graphs, run_all, serialize, toy

P = load_plugin("ISH_degree_weighted")

# Yu et al. (2017) Fig. 1, reconstructed uniquely from Table 2's k(i) and w(i); nodes 1..10 -> indices 0..9
FIG1 = [(1, 4), (1, 10), (2, 4), (3, 4), (4, 5), (5, 6), (5, 10), (6, 10), (6, 7), (7, 8), (7, 9)]
TABLE2_K = [2, 1, 1, 4, 3, 3, 3, 1, 1, 3]
TABLE2_W = [11, 5, 5, 23, 19, 18, 14, 4, 4, 17]
TABLE2_C = [0.5041, 1.0000, 1.0000, 0.2552, 0.4956, 0.5069, 0.3469, 1.0000, 1.0000, 0.5236]


def test_source_table2_reproduced():
    g = make_graph(10, [(a - 1, b - 1) for a, b in FIG1])
    rows = run_all(P, g)
    assert [r["degree"] for r in rows] == TABLE2_K
    assert [r["node_weight"] for r in rows] == TABLE2_W
    for r, c in zip(rows, TABLE2_C):
        assert r["ISH"] == pytest.approx(c, abs=5e-5)        # table printed to 4 decimals
    assert rows[4]["ISH"] == pytest.approx(0.4956, abs=5e-5)  # worked example for node 5, p. 320


def test_hand_computed_toys():
    assert [r["ISH"] for r in run_all(P, toy("triangle"))] == pytest.approx([1.125] * 3, abs=1e-15)
    star = run_all(P, toy("star3"))
    assert star[0]["ISH"] == pytest.approx(1 / 3, abs=1e-15) and star[1]["ISH"] == 1.0
    assert [r["ISH"] for r in run_all(P, toy("path3"))] == pytest.approx([1.0, 0.5, 1.0], abs=1e-15)
    assert [r["ISH"] for r in run_all(P, toy("k4"))] == pytest.approx([75 / 81] * 4, abs=1e-15)
    iso = run_all(P, toy("tri_edge_isolate"))[5]
    assert iso["ISH"] is None and iso["undefined_reason"] == "ISOLATE_UNDEFINED_W_ZERO"


def test_oracle_agrees_on_random_graphs():
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        assert P.oracle(g, run_all(P, g), P.PARAMETERS)["status"] == "PASS"


def test_determinism_and_corruption():
    g = list(random_graphs(5, seed=4))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    rows = run_all(P, toy("path3"))
    rows[1] = dict(rows[1], ISH=0.6)
    assert P.oracle(toy("path3"), rows, P.PARAMETERS)["status"] == "FAIL"
