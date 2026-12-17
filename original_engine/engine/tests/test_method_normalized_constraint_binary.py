"""Tests for the normalized_constraint_binary plugin (E&B20 Eq. (5) + registered k<2 convention)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("normalized_constraint_binary")
CONV = "K_LT_2_NORMALIZED_1_REGISTERED_CONVENTION_NOT_EQ5"


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


@pytest.mark.parametrize("name,node,raw,expected", [
    ("star3", "n000", 1 / 3, 0.0),
    ("triangle", "n000", 9 / 8, 1.0),
    ("path3", "n001", 0.5, 0.0),
    ("k4", "n000", 25 / 27, 1.0),
    ("tri_edge_isolate", "n001", 9 / 8, 1.0),
])
def test_hand_computed_toys(name, node, raw, expected):
    row = _by_id(run_all(P, toy(name)))[node]
    assert row["raw_constraint"] == pytest.approx(raw, abs=1e-14)
    assert row["normalized_constraint"] == pytest.approx(expected, abs=1e-13)
    assert row["boundary_convention"] is None


def test_degree_one_and_isolate_follow_registered_convention():
    rows = _by_id(run_all(P, toy("tri_edge_isolate")))
    leaf, iso = rows["n003"], rows["n005"]
    assert leaf["raw_constraint"] == 1.0 and leaf["normalized_constraint"] == 1.0
    assert leaf["boundary_convention"] == CONV and leaf["undefined_reason"] is None
    assert iso["raw_constraint"] is None and iso["constraint_minimum"] is None
    assert iso["normalized_constraint"] == 1.0 and iso["boundary_convention"] == CONV
    assert iso["undefined_reason"] == "ISOLATE_RAW_CONSTRAINT_AND_BOUNDS_UNDEFINED"


def test_oracle_and_full_native_agreement_on_random_graphs():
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
            if np.isnan(raw[i]):
                assert row["raw_constraint"] is None
            else:
                assert row["raw_constraint"] == pytest.approx(raw[i], abs=1e-13)
            exp = native.normalize_binary_constraint(raw[i], g["degree"][i])
            assert row["normalized_constraint"] == pytest.approx(exp, abs=1e-12)


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []


def test_oracle_detects_corruption():
    g = toy("path3")
    rows = run_all(P, g)
    rows[1] = dict(rows[1], normalized_constraint=0.1)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
