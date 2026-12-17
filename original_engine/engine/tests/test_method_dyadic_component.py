"""Tests for the dyadic_component plugin (E&B20 Eq. (1), binary)."""
import pytest

from _burt_test_support import asymmetric_graph, dense, load_plugin, random_graphs, run_all, serialize, toy

P = load_plugin("dyadic_component")
A = 1e-14


def _by_unit(rows):
    return {r["unit_id"]: r for r in rows}


@pytest.mark.parametrize("name,unit,expected", [
    ("star3", "n000|n001", 1 / 9),
    ("star3", "n002|n000", 1.0),
    ("triangle", "n000|n001", 9 / 16),
    ("path3", "n001|n002", 0.25),
    ("k4", "n003|n000", 25 / 81),
    ("tri_edge_isolate", "n003|n004", 1.0),
])
def test_hand_computed_toys(name, unit, expected):
    assert _by_unit(run_all(P, toy(name)))[unit]["c_ij"] == pytest.approx(expected, abs=A)


def test_dyad_support_and_isolate_placeholder():
    rows = run_all(P, toy("tri_edge_isolate"))
    assert len(rows) == 2 * 4 + 1
    iso = _by_unit(rows)["n005|"]
    assert iso["alter_id"] is None and iso["c_ij"] is None
    assert iso["undefined_reason"] == "ISOLATE_UNDEFINED_NO_ALTERS"


def test_oracle_agrees_on_random_graphs():
    graphs = list(random_graphs(60))
    assert len(graphs) >= 50
    for g in graphs:
        result = P.oracle(g, run_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result


def test_full_dense_native_agreement_and_row_sum_identity():
    from _burt_eb20_common import load_native

    native = load_native("native_eb20_constraint_decomposition")
    for g in random_graphs(60, seed=7):
        res = native.constraint_decomposition(dense(g))
        pos = {node: i for i, node in enumerate(g["node_ids"])}
        sums = {}
        for row in run_all(P, g):
            if row["alter_id"] is None:
                continue
            i, j = pos[row["ego_id"]], pos[row["alter_id"]]
            assert row["c_ij"] == pytest.approx(res["dyadic_constraint_components"][i, j], abs=1e-13)
            sums[i] = sums.get(i, 0.0) + row["c_ij"]
        for i, total in sums.items():
            assert total == pytest.approx(res["overall_constraint"][i], abs=1e-13)


def test_determinism_and_guards():
    g = list(random_graphs(5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    assert P.domain_check(asymmetric_graph()) != []


def test_oracle_detects_missing_dyad():
    g = toy("k4")
    rows = run_all(P, g)[1:]
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"


def test_graph_level_returns_all_dyads_for_pair_mode():
    """Regression (2026-12-08): UNIT_LEVEL "pair" runs in graph mode; graph_level must not return None."""
    for name in ("star3", "triangle", "tri_edge_isolate", "k4"):
        g = toy(name)
        rows = P.graph_level(g, P.PARAMETERS)
        assert rows is not None
        assert serialize(rows) == serialize(run_all(P, g))
