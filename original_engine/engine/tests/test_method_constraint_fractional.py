"""Tests for the constraint_fractional plugin (Burt constraint on sum_p 1/(team_size-1) weights)."""
import pytest

from _burt_test_support import load_plugin, random_weighted, run_all, serialize, toy, weighted_toy

P = load_plugin("constraint_fractional")
PC = load_plugin("constraint_count")

# triangle teams: A {0,1,2} gives 1/2 per pair, B {0,1} gives 1 -> w01=1.5, w02=0.5, w12=0.5
TEAMS = (("n000", "n001", "n002"), ("n000", "n001"))


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


def test_hand_computed_triangle_fractional():
    g = weighted_toy("fractional_tie_weights", 3, TEAMS)
    assert P.domain_check(g) == []
    rows = _by_id(run_all(P, g))
    assert rows["n000"]["constraint"] == pytest.approx(0.765625 + 0.19140625, abs=1e-14)
    assert rows["n002"]["constraint"] == pytest.approx(1.53125, abs=1e-14)
    assert rows["n000"]["strength"] == pytest.approx(2.0, abs=1e-15)


def test_two_member_teams_equal_count_variant():
    teams = (("n000", "n001"), ("n000", "n001"), ("n001", "n002"), ("n002", "n003"), ("n000", "n002"))
    gf = weighted_toy("fractional_tie_weights", 5, teams)
    gc = weighted_toy("tie_counts", 5, teams)
    for f, c in zip(run_all(P, gf), run_all(PC, gc)):
        assert f["constraint"] == c["constraint"] or f["constraint"] == pytest.approx(c["constraint"], abs=1e-15)


def test_isolate_undefined_and_missing_input_blocks():
    g = weighted_toy("fractional_tie_weights", 4, TEAMS)
    row = _by_id(run_all(P, g))["n003"]
    assert row["constraint"] is None and row["undefined_reason"] == "ISOLATE_UNDEFINED"
    assert P.domain_check(toy("triangle"))[0].startswith("DOMAIN_INPUT_NOT_AVAILABLE:fractional_tie_weights")


def test_oracle_agrees_on_random_weighted_graphs():
    graphs = list(random_weighted("fractional_tie_weights", 60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        result = P.oracle(g, run_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result


def test_full_dense_native_agreement():
    from _burt_eb20_common import load_native
    import numpy as np

    native = load_native("native_burt_constraint_methods")
    for g in random_weighted("fractional_tie_weights", 60, seed=5):
        n = g["node_count"]
        A = np.zeros((n, n))
        for (i, j), w in g["domain_inputs"]["fractional_tie_weights"]["pair_weight"].items():
            A[i, j] = A[j, i] = w
        full = native.constraint_fractional(A)
        for i, row in enumerate(run_all(P, g)):
            assert (row["constraint"] is None) if np.isnan(full[i]) else row["constraint"] == pytest.approx(full[i], abs=1e-13)


def test_determinism_and_corruption():
    g = list(random_weighted("fractional_tie_weights", 5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    g = weighted_toy("fractional_tie_weights", 3, TEAMS)
    rows = run_all(P, g)
    rows[2] = dict(rows[2], constraint=1.5)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
