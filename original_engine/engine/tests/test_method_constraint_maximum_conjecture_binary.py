"""Tests for the constraint_maximum_conjecture_binary plugin (E&B20 Eq. (4))."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, make_graph, random_graphs, run_all, serialize, toy

P = load_plugin("constraint_maximum_conjecture_binary")


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,expected", [
    ("star3", "n000", 25 / 27), ("star3", "n001", 1.0), ("triangle", "n000", 9 / 8),
    ("k4", "n001", 25 / 27), ("tri_edge_isolate", "n003", 1.0),
])
def test_hand_computed_toys(name, node, expected):
    row = _by_id(run_all(P, toy(name)))[node]
    assert row["constraint_maximum_conjecture_binary"] == pytest.approx(expected, abs=1e-15)
    assert row["maximum_status"] == "EQ4_CONJECTURE_COMPLETE_EGO_K_LT_8"


def test_k8_uses_conjectured_branch():
    g = make_graph(9, [(0, j) for j in range(1, 9)])
    row = _by_id(run_all(P, g))["n000"]
    assert row["constraint_maximum_conjecture_binary"] == pytest.approx(81 * 92 / (4 * 8 ** 4), abs=1e-15)
    assert row["maximum_status"] == "EQ4_CONJECTURE_SHADOW_EGO_K_GE_8"


def test_isolate_is_undefined():
    row = _by_id(run_all(P, toy("tri_edge_isolate")))["n005"]
    assert row["constraint_maximum_conjecture_binary"] is None and row["maximum_status"] is None


def test_oracle_and_native_raw_constraint_never_exceeds_bound():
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
                assert raw[i] <= row["constraint_maximum_conjecture_binary"] + 1e-14


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []


def test_oracle_detects_corruption():
    g = toy("k4")
    rows = run_all(P, g)
    rows[0] = dict(rows[0], constraint_maximum_conjecture_binary=0.9)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
