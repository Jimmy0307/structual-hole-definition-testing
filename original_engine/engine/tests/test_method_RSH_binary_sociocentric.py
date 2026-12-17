"""Tests for the RSH_binary_sociocentric plugin (Burt 2015, pp. 153-154)."""
import pytest

from _burt_test_support import load_plugin, make_graph, random_graphs, run_all, serialize, toy

P = load_plugin("RSH_binary_sociocentric")


def _rows(g):
    return run_all(P, g)


def test_hand_computed_toys():
    star = _rows(toy("star3"))
    assert star[0]["RSH"] == 0.0 and star[0]["RSH_normalized"] == 0.0      # leaves only reach A through ego
    assert all(r["RSH"] == 0.0 and r["RSH_normalized"] is None for r in star[1:])
    assert [r["RSH"] for r in _rows(toy("triangle"))] == [0.0] * 3
    path = _rows(toy("path3"))
    assert path[1]["RSH"] == 0.0 and path[1]["RSH_normalized"] == 0.0
    iso = _rows(toy("tri_edge_isolate"))[5]
    assert iso["RSH"] == 0.0 and iso["RSH_normalized"] is None and iso["undefined_reason"]
    assert [r["RSH"] for r in _rows(toy("k4"))] == [0.0] * 4


def test_native_receipt_fixture_and_reinforcement():
    # extended_measures.py analytic fixture: 0-{1,2}, 1-3, 2-4 -> RSH(0) = 0.5, normalized 0.5
    s = make_graph(5, [(0, 1), (0, 2), (1, 3), (2, 4)])
    r0 = _rows(s)[0]
    assert r0["RSH"] == pytest.approx(0.5, abs=1e-15) and r0["RSH_normalized"] == pytest.approx(0.5, abs=1e-15)
    # each alter fully embedded in its own 2-clique away from the other: b's contacts {ego, x, y}
    g = make_graph(7, [(0, 1), (0, 2), (1, 3), (1, 4), (3, 4), (2, 5), (2, 6), (5, 6)])
    assert _rows(g)[0]["RSH"] == pytest.approx(2 / 3, abs=1e-15)   # per side 2/3, averaged


def test_oracle_agrees_on_random_graphs():
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        assert P.oracle(g, run_all(P, g), P.PARAMETERS)["status"] == "PASS"


def test_determinism_and_corruption():
    g = list(random_graphs(5, seed=9))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    s = make_graph(5, [(0, 1), (0, 2), (1, 3), (2, 4)])
    rows = _rows(s)
    rows[0] = dict(rows[0], RSH=0.4)
    assert P.oracle(s, rows, P.PARAMETERS)["status"] == "FAIL"
