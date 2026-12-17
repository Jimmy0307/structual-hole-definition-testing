"""Tests for the constraint_count plugin (Burt constraint on integer co-assignment counts)."""
import pytest

from _burt_test_support import load_plugin, random_weighted, run_all, serialize, toy, weighted_toy

P = load_plugin("constraint_count")
TB = load_plugin("three_term_decomposition")

# triangle teams: patent A {0,1,2}, patent B {0,1} -> counts (0,1)=2, (0,2)=1, (1,2)=1
TEAMS = (("n000", "n001", "n002"), ("n000", "n001"))


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


def test_hand_computed_triangle_counts():
    g = weighted_toy("tie_counts", 3, TEAMS)
    assert P.domain_check(g) == []
    rows = _by_id(run_all(P, g))
    assert rows["n000"]["constraint"] == pytest.approx(25 / 36 + 25 / 81, abs=1e-14)
    assert rows["n002"]["constraint"] == pytest.approx(25 / 18, abs=1e-14)
    assert rows["n000"]["strength"] == 3.0


def test_unit_counts_reduce_to_binary_constraint():
    for name in ("star3", "triangle", "path3", "tri_edge_isolate", "k4"):
        base = toy(name)
        teams = tuple((base["node_ids"][a], base["node_ids"][b]) for a, b in
                      ((i, j) for i, nbrs in enumerate(base["adjacency"]) for j in nbrs if i < j))
        g = weighted_toy("tie_counts", base["node_count"], teams)
        for w, b in zip(run_all(P, g), run_all(TB, g)):
            assert (w["constraint"] is None) == (b["overall_constraint"] is None)
            if w["constraint"] is not None:
                assert w["constraint"] == pytest.approx(b["overall_constraint"], abs=1e-14)


def test_isolate_undefined_and_missing_input_blocks():
    g = weighted_toy("tie_counts", 4, TEAMS)
    row = _by_id(run_all(P, g))["n003"]
    assert row["constraint"] is None and row["undefined_reason"] == "ISOLATE_UNDEFINED"
    assert P.domain_check(toy("triangle"))[0].startswith("DOMAIN_INPUT_NOT_AVAILABLE:tie_counts")
    unknown = P.attach_domain_inputs(toy("triangle"), "no_such_window")
    assert P.domain_check(unknown)[0].startswith("DOMAIN_INPUT_NOT_AVAILABLE")


def test_oracle_agrees_on_random_weighted_graphs():
    graphs = list(random_weighted("tie_counts", 60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        result = P.oracle(g, run_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result


def test_full_dense_native_agreement():
    from _burt_eb20_common import load_native
    import numpy as np

    native = load_native("native_burt_constraint_methods")
    for g in random_weighted("tie_counts", 60, seed=5):
        n = g["node_count"]
        A = np.zeros((n, n))
        pw = g["domain_inputs"]["tie_counts"]["pair_weight"]
        for (i, j), w in pw.items():
            A[i, j] = A[j, i] = w
        full = native.constraint_count(A)
        for i, row in enumerate(run_all(P, g)):
            assert (row["constraint"] is None) if np.isnan(full[i]) else row["constraint"] == pytest.approx(full[i], abs=1e-13)


def test_determinism_no_mutation_and_corruption():
    g = list(random_weighted("tie_counts", 5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    base = toy("triangle")
    P.attach_domain_inputs(base, "no_such_window")
    assert "domain_inputs" not in base
    g = weighted_toy("tie_counts", 3, TEAMS)
    rows = run_all(P, g)
    rows[0] = dict(rows[0], constraint=rows[0]["constraint"] + 1e-6)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
