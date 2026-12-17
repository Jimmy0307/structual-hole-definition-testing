"""Tests for the triadic_quadratic_components plugin (E&B20 Eq. (2) alter-path terms, binary)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("triadic_quadratic_components")
A = 1e-14


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,expected", [
    ("star3", "n000", (0.0, 0.0)),
    ("triangle", "n002", (0.5, 0.125)),
    ("path3", "n001", (0.0, 0.0)),
    ("k4", "n000", (4 / 9, 4 / 27)),
    ("tri_edge_isolate", "n004", (0.0, 0.0)),
])
def test_hand_computed_toys(name, node, expected):
    row = _by_id(run_all(P, toy(name)))[node]
    assert (row["C_density"], row["C_hierarchy"]) == pytest.approx(expected, abs=A)


def test_isolate_is_undefined():
    row = _by_id(run_all(P, toy("tri_edge_isolate")))["n005"]
    assert row["C_density"] is None and row["C_hierarchy"] is None
    assert row["undefined_reason"] == "ISOLATE_UNDEFINED"


def test_oracle_agrees_on_random_graphs():
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        result = P.oracle(g, run_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result


def test_full_dense_native_agreement():
    from _burt_eb20_common import load_native
    import numpy as np

    native = load_native("native_eb20_constraint_decomposition")
    for g in random_graphs(60, seed=7):
        tri = native.constraint_decomposition(dense(g))["triadic_quadratic_components"]
        for i, row in enumerate(run_all(P, g)):
            for key in ("C_density", "C_hierarchy"):
                exp = tri[key][i]
                assert (row[key] is None) if np.isnan(exp) else row[key] == pytest.approx(exp, abs=1e-13)


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []
    with pytest.raises(ValueError):
        P.compute_chunk(g, [0], {})


def test_oracle_detects_corruption():
    g = toy("triangle")
    rows = run_all(P, g)
    rows[1] = dict(rows[1], C_hierarchy=0.2)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
