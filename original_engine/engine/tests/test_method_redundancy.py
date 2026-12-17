"""Tests for the redundancy plugin (Borgatti 1997 binary shortcut 2t/n)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("redundancy")


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,expected", [
    ("star3", "n000", 0.0), ("star3", "n001", 0.0), ("triangle", "n000", 1.0),
    ("path3", "n001", 0.0), ("k4", "n002", 2.0), ("tri_edge_isolate", "n002", 1.0),
    ("tri_edge_isolate", "n003", 0.0),
])
def test_hand_computed_toys(name, node, expected):
    row = _by_id(run_all(P, toy(name)))[node]
    assert row["redundancy"] == pytest.approx(expected, abs=1e-15)
    assert row["boundary_convention"] is None


def test_isolate_is_zero_by_registered_identity():
    row = _by_id(run_all(P, toy("tri_edge_isolate")))["n005"]
    assert row["redundancy"] == 0.0
    assert row["boundary_convention"] == "ISOLATE_ZERO_BY_REGISTERED_IDENTITY"


def test_oracle_and_full_native_agreement_on_random_graphs():
    from _burt_eb20_common import load_native

    native = load_native("native_burt_constraint_methods")
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        rows = run_all(P, g)
        result = P.oracle(g, rows, P.PARAMETERS)
        assert result["status"] == "PASS", result
        full = native.redundancy_binary(dense(g))
        for i, row in enumerate(rows):
            assert row["redundancy"] == pytest.approx(full[i], abs=1e-13)


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []


def test_oracle_detects_corruption():
    g = toy("k4")
    rows = run_all(P, g)
    rows[2] = dict(rows[2], redundancy=1.5)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
