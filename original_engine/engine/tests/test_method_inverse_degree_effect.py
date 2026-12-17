"""Tests for the inverse_degree_effect plugin (C_size = 1/k, binary)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("inverse_degree_effect")


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,expected", [
    ("star3", "n000", 1 / 3), ("star3", "n003", 1.0), ("triangle", "n001", 0.5),
    ("path3", "n001", 0.5), ("k4", "n000", 1 / 3), ("tri_edge_isolate", "n004", 1.0),
])
def test_hand_computed_toys(name, node, expected):
    assert _by_id(run_all(P, toy(name)))[node]["inverse_degree_effect"] == pytest.approx(expected, abs=1e-15)


def test_isolate_is_undefined():
    row = _by_id(run_all(P, toy("tri_edge_isolate")))["n005"]
    assert row["inverse_degree_effect"] is None and row["undefined_reason"] == "ISOLATE_UNDEFINED"


def test_oracle_and_full_native_agreement_on_random_graphs():
    from _burt_eb20_common import load_native
    import numpy as np

    native = load_native("native_eb20_constraint_decomposition")
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        rows = run_all(P, g)
        assert P.oracle(g, rows, P.PARAMETERS)["status"] == "PASS"
        full = native.inverse_degree_effect(dense(g))
        for i, row in enumerate(rows):
            assert (row["inverse_degree_effect"] is None) if np.isnan(full[i]) else row["inverse_degree_effect"] == pytest.approx(full[i], abs=1e-15)


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []


def test_oracle_detects_corruption():
    g = toy("star3")
    rows = run_all(P, g)
    rows[0] = dict(rows[0], inverse_degree_effect=0.5)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
