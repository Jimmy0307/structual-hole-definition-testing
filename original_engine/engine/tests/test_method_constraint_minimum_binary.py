"""Tests for the constraint_minimum_binary plugin (E&B20 minimum 1/k)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("constraint_minimum_binary")


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,expected", [
    ("star3", "n000", 1 / 3), ("star3", "n001", 1.0), ("triangle", "n000", 0.5),
    ("k4", "n001", 1 / 3), ("tri_edge_isolate", "n003", 1.0),
])
def test_hand_computed_toys(name, node, expected):
    assert _by_id(run_all(P, toy(name)))[node]["constraint_minimum_binary"] == pytest.approx(expected, abs=1e-15)


def test_isolate_is_undefined():
    row = _by_id(run_all(P, toy("tri_edge_isolate")))["n005"]
    assert row["constraint_minimum_binary"] is None and row["undefined_reason"] == "ISOLATE_K0_BOUND_UNDEFINED"


def test_minimum_is_attained_by_star_and_bounds_native_raw_constraint():
    from _burt_eb20_common import load_native
    import numpy as np

    native = load_native("native_eb20_binary_constraint_bounds")
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        rows = run_all(P, g)
        result = P.oracle(g, rows, P.PARAMETERS)
        assert result["status"] == "PASS", result
        raw = native.binary_constraint(dense(g))
        for i, row in enumerate(rows):
            if not np.isnan(raw[i]):
                assert raw[i] >= row["constraint_minimum_binary"] - 1e-14


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []


def test_oracle_detects_corruption():
    g = toy("star3")
    rows = run_all(P, g)
    rows[0] = dict(rows[0], constraint_minimum_binary=0.3)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
