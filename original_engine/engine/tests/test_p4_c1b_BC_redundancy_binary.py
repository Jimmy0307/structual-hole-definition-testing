"""P4 Lane C1b: plugin BC_redundancy_binary (BC18 Eq. (6) r_ij, reported as the ego sum used in Eq. (7))."""
import random

import pytest

import _p4_c1b_testutil as U

RED = U.plugin("BC_redundancy_binary")


def test_interface_and_layer_domain():
    U.check_interface("BC_redundancy_binary", ("assignee_patent_incidence",), "two_mode", "node")
    assert RED.OUTPUT_COLUMNS == ["node_id", "affiliations", "same_class_contacts", "redundancy_sum"]
    assert RED.PARAMETERS["unit"] == "ego_sum_of_eq6_r_ij"


def test_bc18_figure3_text_and_native_fixture():
    rows = U.rows_all(RED, U.two_mode_graph({"i": {"x", "y"}, "j": {"x"}, "k": {"y"}, "l": {"y"}}))
    assert rows[0]["redundancy_sum"] == pytest.approx(2 / 3, abs=1e-15)             # k, l: 1/3 each; j: 0
    L = {"e": {"p", "q"}, "a": {"p", "r"}, "b": {"p"}, "c": {"q", "r"}, "d": {"q"}, "solo": {"s"}}
    by_label = dict(zip(sorted(L), U.rows_all(RED, U.two_mode_graph(L))))
    assert by_label["e"]["redundancy_sum"] == pytest.approx(1.0, abs=1e-15)          # 4 x 1/4; r(a,c) excluded
    assert by_label["solo"]["redundancy_sum"] == 0.0


def test_es_identity_es_equals_contacts_minus_redundancy():
    es = U.plugin("BC_effective_size_binary")
    rng = random.Random(21)
    for _ in range(60):
        g = U.two_mode_graph(U.random_incidence(rng, rng.randint(3, 9), rng.randint(2, 7), 0.4))
        for a, b in zip(U.rows_all(RED, g), U.rows_all(es, g)):
            assert b["effective_size"] == pytest.approx(a["same_class_contacts"] - a["redundancy_sum"], abs=1e-12)


def _check(Lmap, oracle_mod):
    rows = U.rows_all(RED, U.two_mode_graph(Lmap))
    Li, Ri, _ = U.index_maps(Lmap)
    for i, row in enumerate(rows):
        exp = oracle_mod.bc18_bruteforce(Li, Ri, i)
        assert row["same_class_contacts"] == exp["same_class_contacts"]
        assert row["redundancy_sum"] == pytest.approx(exp["redundancy_sum"], abs=1e-12)


def test_exhaustive_small_incidences_and_random_vs_formula():
    oracle_mod = U.lane_c1_oracle()
    for na, ne in ((3, 3), (3, 4), (4, 3)):
        for L, _ in oracle_mod.incidences(na, ne):
            _check(L, oracle_mod)
    rng = random.Random(20261214)
    for _ in range(150):
        _check(U.random_incidence(rng, rng.randint(4, 9), rng.randint(3, 8), rng.choice([0.25, 0.4, 0.6])), oracle_mod)


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(16)
    for idx in range(40):
        L = U.random_incidence(rng, rng.randint(3, 12), rng.randint(2, 9), rng.choice([0.2, 0.4, 0.6]))
        if not any(L.values()):
            continue
        g = U.sidecar_two_mode(tmp_path / f"g{idx}", L)
        assert RED.domain_check(g) == []
        result = RED.oracle(g, U.rows_all(RED, g), RED.PARAMETERS)
        assert result["status"] == "PASS", result


def test_oracle_detects_corruption_and_determinism(tmp_path):
    g = U.sidecar_two_mode(tmp_path / "f", {"e": {"p", "q"}, "a": {"p", "r"}, "b": {"p"}, "c": {"q", "r"}, "d": {"q"}})
    rows = U.rows_all(RED, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(RED, g))
    bad = [dict(r) for r in rows]
    bad[-1]["redundancy_sum"] -= 1e-9
    assert RED.oracle(g, bad, RED.PARAMETERS)["status"] == "FAIL"


def test_parity_real_window_assignee_2017_sample():
    import _p4_c1b_common as K

    g = U.real_graph("assignee_patent_incidence", "year_2017")
    assert RED.domain_check(g) == []
    native = K.load_native("native_two_mode")
    Lm, Rm = K.incidence_maps(g)
    rng = random.Random(8)
    sample = sorted(rng.sample(range(g["node_count"]), 300))
    for i, row in zip(sample, RED.compute_chunk(g, sample, RED.PARAMETERS)):
        assert row["redundancy_sum"] == native.optimized(Lm, Rm, i)["redundancy_sum"]
        assert row["redundancy_sum"] == pytest.approx(native.reference(Lm, Rm, i)["redundancy_sum"], abs=1e-9)
