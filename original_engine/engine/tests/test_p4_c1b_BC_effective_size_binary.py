"""P4 Lane C1b: plugin BC_effective_size_binary (BC18 Eq. (7), binary, assignee actor side)."""
import random

import pytest

import _p4_c1b_testutil as U

ES = U.plugin("BC_effective_size_binary")


def test_interface_and_layer_domain():
    U.check_interface("BC_effective_size_binary", ("assignee_patent_incidence",), "two_mode", "node")
    assert ES.OUTPUT_COLUMNS == ["node_id", "affiliations", "same_class_contacts", "effective_size"]


def test_bc18_figure3_text_and_native_fixture():
    # BC18 Fig. 3 text: one isolated contact plus a pair of redundant alters -> ES = 3 - 2/3
    rows = U.rows_all(ES, U.two_mode_graph({"i": {"x", "y"}, "j": {"x"}, "k": {"y"}, "l": {"y"}}))
    assert rows[0]["same_class_contacts"] == 3 and rows[0]["effective_size"] == pytest.approx(3 - 2 / 3, abs=1e-15)
    # native fixture: affiliation r(a, c) lies outside e's boundary; solo actor has no contacts -> 0
    L = {"e": {"p", "q"}, "a": {"p", "r"}, "b": {"p"}, "c": {"q", "r"}, "d": {"q"}, "solo": {"s"}}
    by_label = dict(zip(sorted(L), U.rows_all(ES, U.two_mode_graph(L))))
    assert by_label["e"]["effective_size"] == 3.0
    assert by_label["solo"]["effective_size"] == 0.0 and by_label["solo"]["same_class_contacts"] == 0


def _check(Lmap, oracle_mod):
    rows = U.rows_all(ES, U.two_mode_graph(Lmap))
    Li, Ri, _ = U.index_maps(Lmap)
    for i, row in enumerate(rows):
        exp = oracle_mod.bc18_bruteforce(Li, Ri, i)
        assert row["same_class_contacts"] == exp["same_class_contacts"]
        assert row["effective_size"] == pytest.approx(exp["effective_size_native"], abs=1e-12)
        assert row["affiliations"] == len(Lmap[sorted(Lmap)[i]])


def test_exhaustive_small_incidences_and_random_vs_formula():
    oracle_mod = U.lane_c1_oracle()
    cases = 0
    for na, ne in ((3, 3), (3, 4), (4, 3)):
        for L, _ in oracle_mod.incidences(na, ne):
            _check(L, oracle_mod)
            cases += 1
    rng = random.Random(20261213)
    for _ in range(150):
        _check(U.random_incidence(rng, rng.randint(4, 9), rng.randint(3, 8), rng.choice([0.25, 0.4, 0.6])), oracle_mod)
    assert cases == 8704


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(15)
    for idx in range(40):
        L = U.random_incidence(rng, rng.randint(3, 12), rng.randint(2, 9), rng.choice([0.2, 0.4, 0.6]))
        if not any(L.values()):
            continue
        g = U.sidecar_two_mode(tmp_path / f"g{idx}", L)
        assert ES.domain_check(g) == []
        result = ES.oracle(g, U.rows_all(ES, g), ES.PARAMETERS)
        assert result["status"] == "PASS", result
    g = U.sidecar_two_mode(tmp_path / "cpc", {0: {"a"}, 1: {"a"}}, layer="CPC_patent_incidence")
    assert ES.domain_check(g)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")


def test_oracle_detects_corruption_and_determinism(tmp_path):
    g = U.sidecar_two_mode(tmp_path / "f", {"i": {"x", "y"}, "j": {"x"}, "k": {"y"}, "l": {"y"}})
    rows = U.rows_all(ES, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(ES, g))
    bad = [dict(r) for r in rows]
    bad[0]["effective_size"] += 1e-9
    assert ES.oracle(g, bad, ES.PARAMETERS)["status"] == "FAIL"


def test_parity_real_window_assignee_2017_sample():
    import _p4_c1b_common as K

    g = U.real_graph("assignee_patent_incidence", "year_2017")
    assert ES.domain_check(g) == []
    native = K.load_native("native_two_mode")
    Lm, Rm = K.incidence_maps(g)
    rng = random.Random(7)
    sample = sorted(set(rng.sample(range(g["node_count"]), 300)) | set(sorted(range(g["node_count"]), key=lambda i: -g["degree"][i])[:5]))
    for i, row in zip(sample, ES.compute_chunk(g, sample, ES.PARAMETERS)):
        ref = native.reference(Lm, Rm, i)                    # the native's own independent set-based reference
        assert row["effective_size"] == native.optimized(Lm, Rm, i)["effective_size_native"]
        assert row["effective_size"] == pytest.approx(ref["effective_size_native"], abs=1e-9)
