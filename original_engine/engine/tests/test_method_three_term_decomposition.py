"""Tests for the three_term_decomposition plugin (E&B20 Eq. (2), binary)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("three_term_decomposition")
A = 1e-14


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,expected", [
    ("star3", "n000", (1 / 3, 0.0, 0.0)),
    ("star3", "n001", (1.0, 0.0, 0.0)),
    ("triangle", "n000", (0.5, 0.5, 0.125)),
    ("path3", "n001", (0.5, 0.0, 0.0)),
    ("path3", "n000", (1.0, 0.0, 0.0)),
    ("k4", "n002", (1 / 3, 4 / 9, 4 / 27)),
    ("tri_edge_isolate", "n001", (0.5, 0.5, 0.125)),
    ("tri_edge_isolate", "n003", (1.0, 0.0, 0.0)),
])
def test_hand_computed_toys(name, node, expected):
    row = _by_id(run_all(P, toy(name)))[node]
    got = (row["C_size"], row["C_density"], row["C_hierarchy"])
    assert got == pytest.approx(expected, abs=A)
    assert row["overall_constraint"] == pytest.approx(sum(expected), abs=A)
    assert row["undefined_reason"] is None


def test_isolate_is_undefined():
    row = _by_id(run_all(P, toy("tri_edge_isolate")))["n005"]
    assert row["degree"] == 0
    assert row["C_size"] is None and row["overall_constraint"] is None
    assert row["undefined_reason"] == "ISOLATE_UNDEFINED"


def test_oracle_agrees_on_random_graphs():
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        result = P.oracle(g, run_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result


def test_full_dense_native_agreement_on_random_graphs():
    from _burt_eb20_common import load_native
    import numpy as np

    native = load_native("native_eb20_constraint_decomposition")
    for g in random_graphs(60, seed=7):
        res = native.constraint_decomposition(dense(g))
        for i, row in enumerate(run_all(P, g)):
            for key in ("C_size", "C_density", "C_hierarchy"):
                exp = res["three_terms"][key][i]
                if np.isnan(exp):
                    assert row[key] is None
                else:
                    assert row[key] == pytest.approx(exp, abs=1e-13)


def test_determinism_and_chunk_independence():
    g = list(random_graphs(5, seed=11))[-1]
    full = run_all(P, g)
    assert serialize(full) == serialize(run_all(P, g))
    n = g["node_count"]
    chunks = P.compute_chunk(g, list(range(0, n // 2)), P.PARAMETERS) + P.compute_chunk(g, list(range(n // 2, n)), P.PARAMETERS)
    assert serialize(chunks) == serialize(full)


def test_domain_and_parameter_guards():
    assert P.domain_check(asymmetric_graph()) != []
    with pytest.raises(ValueError):
        P.compute_chunk(toy("k4"), [0], {"tie_weight": 2.0})
    with pytest.raises(ValueError):
        P.compute_chunk(toy("k4"), [0, 0], P.PARAMETERS)
    assert P.graph_level(toy("k4"), P.PARAMETERS) is None
    # P3: est_output_bytes (and a model block) are added; the harness moves extra keys into estimate["extra"]
    assert {"work_units", "est_seconds", "est_peak_rss_bytes", "est_output_bytes"} <= set(P.estimate_work(toy("k4")))


def test_oracle_detects_corruption():
    g = toy("k4")
    rows = run_all(P, g)
    rows[0] = dict(rows[0], C_density=rows[0]["C_density"] + 1e-6)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
