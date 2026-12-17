"""P4 Lane C1b: plugin BC_constraint_dyadic (BC18 Eq. (8), binary dyadic c_ij, assignee actor side, pair rows)."""
import random

import pytest

import _p4_c1b_testutil as U

DY = U.plugin("BC_constraint_dyadic")


def test_interface_and_layer_domain():
    U.check_interface("BC_constraint_dyadic", ("assignee_patent_incidence",), "two_mode", "pair")
    assert DY.OUTPUT_COLUMNS == ["unit_id", "ego_id", "alter_id", "c_ij"]


def test_bc18_examples_hand_computed():
    g = U.two_mode_graph({"i": {"x", "y"}, "j": {"x"}, "k": {"y"}, "l": {"y"}})
    rows = {r["unit_id"]: r["c_ij"] for r in U.rows_all(DY, g)}
    # ego i (a000): Ups*(i) = {x, y}; each alter shares one -> (1/2)^2
    assert [rows[f"a000|a00{n}"] for n in (1, 2, 3)] == [0.25, 0.25, 0.25]
    # ego k (a002): only y, members {i,k,l} -> c = 1 for i and l
    assert rows["a002|a000"] == 1.0 and rows["a002|a003"] == 1.0
    L = {"e": {"p", "q"}, "a": {"p", "r"}, "b": {"p"}, "c": {"q", "r"}, "d": {"q"}, "solo": {"s"}}
    rows = U.rows_all(DY, U.two_mode_graph(L))
    e_rows = [r for r in rows if r["ego_id"] == "a004"]                  # sorted labels: a b c d e solo
    assert sum(r["c_ij"] for r in e_rows) == 1.0 and len(e_rows) == 4
    assert not [r for r in rows if r["ego_id"] == "a005"]               # pendant-only ego: no dyads


def _check(Lmap, oracle_mod):
    g = U.two_mode_graph(Lmap)
    rows = U.rows_all(DY, g)
    Li, Ri, _ = U.index_maps(Lmap)
    got = {(r["ego_id"], r["alter_id"]): r["c_ij"] for r in rows}
    assert len(got) == len(rows) == len({r["unit_id"] for r in rows})
    expected = {}
    for i in range(len(Lmap)):
        for j, c in oracle_mod.bc18_bruteforce(Li, Ri, i)["dyadic"].items():
            expected[(g["node_ids"][i], g["node_ids"][j])] = c
    assert set(got) == set(expected)
    for key, value in expected.items():
        assert got[key] == pytest.approx(value, abs=1e-12)


def test_exhaustive_small_incidences_and_random_vs_formula():
    oracle_mod = U.lane_c1_oracle()
    for na, ne in ((3, 3), (3, 4), (4, 3)):
        for L, _ in oracle_mod.incidences(na, ne):
            _check(L, oracle_mod)
    rng = random.Random(20261215)
    for _ in range(150):
        _check(U.random_incidence(rng, rng.randint(4, 9), rng.randint(3, 8), rng.choice([0.25, 0.4, 0.6])), oracle_mod)


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(17)
    for idx in range(40):
        L = U.random_incidence(rng, rng.randint(3, 12), rng.randint(2, 9), rng.choice([0.2, 0.4, 0.6]))
        if not any(L.values()):
            continue
        g = U.sidecar_two_mode(tmp_path / f"g{idx}", L)
        assert DY.domain_check(g) == []
        result = DY.oracle(g, U.rows_all(DY, g), DY.PARAMETERS)
        assert result["status"] == "PASS", result


def test_oracle_detects_value_missing_and_extra_rows(tmp_path):
    g = U.sidecar_two_mode(tmp_path / "f", {"i": {"x", "y"}, "j": {"x"}, "k": {"y"}, "l": {"y"}})
    rows = U.rows_all(DY, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(DY, g))
    bad = [dict(r) for r in rows]
    bad[0]["c_ij"] += 1e-9
    assert DY.oracle(g, bad, DY.PARAMETERS)["status"] == "FAIL"
    assert DY.oracle(g, rows[1:], DY.PARAMETERS)["status"] == "FAIL"
    extra = rows + [{"unit_id": "a001|a002", "ego_id": "a001", "alter_id": "a002", "c_ij": 0.0}]
    assert DY.oracle(g, extra, DY.PARAMETERS)["status"] == "FAIL"


def test_parity_real_window_assignee_2017_sample():
    import _p4_c1b_common as K

    g = U.real_graph("assignee_patent_incidence", "year_2017")
    assert DY.domain_check(g) == []
    native = K.load_native("bc18_constraint_dyadic")
    Lm, Rm = K.incidence_maps(g)
    ids = g["node_ids"]
    rng = random.Random(9)
    sample = sorted(rng.sample(range(g["node_count"]), 400))
    rows = DY.compute_chunk(g, sample, DY.PARAMETERS)
    expected = [(ids[i], ids[j], c) for i in sample for j, c in native.dyadic_constraint(Lm, Rm, i).items()]
    assert [(r["ego_id"], r["alter_id"], r["c_ij"]) for r in rows] == expected
