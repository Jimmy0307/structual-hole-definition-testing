"""Tests for the JS_seven_count_O1 plugin (Johnson & Sasson 2026, Eq. (4), Table 2; O_j = 1; count weights)."""
import math

import pytest

from _burt_test_support import load_plugin, random_weighted, run_all, serialize, toy, weighted_toy

P = load_plugin("JS_seven_count_O1")
KIND = "tie_counts"
TERMS = ("t1", "t2", "t3", "t4", "t5", "t6", "t7")


def _row(g, idx):
    return run_all(P, g)[idx]


def test_hand_computed_weighted_triad():
    g = weighted_toy(KIND, 4, (("n000", "n001", "n002"), ("n000", "n001")))   # w01=2, w02=1, w12=1; n003 isolate
    r = _row(g, 0)
    expected = [1 / 2, 1 / 18, 0.0, 10 / 27, 25 / 324, 0.0, 0.0]
    assert [r[t] for t in TERMS] == pytest.approx(expected, abs=1e-15)
    assert r["terms_sum"] == pytest.approx(325 / 324, abs=1e-15)               # = E&B20 count constraint
    iso = _row(g, 3)
    assert all(iso[t] is None for t in TERMS) and iso["undefined_reason"] == "ISOLATE_UNDEFINED"


def test_k4_quadriad_and_shadow_terms():
    k4 = weighted_toy(KIND, 4, tuple((f"n{a:03d}", f"n{b:03d}") for a in range(4) for b in range(a + 1, 4)))
    r = _row(k4, 0)
    assert [r[t] for t in TERMS] == pytest.approx([1 / 3, 0, 0, 12 / 27, 6 / 81, 0, 6 / 81], abs=1e-15)
    assert r["terms_sum"] == pytest.approx(75 / 81, abs=1e-15)
    shadow = weighted_toy(KIND, 4, (("n000", "n001"), ("n000", "n002"), ("n000", "n003"), ("n001", "n002"), ("n001", "n003")))
    r = _row(shadow, 0)
    assert r["t6"] == pytest.approx(1 / 18, abs=1e-15) and r["t7"] == 0.0


def test_degree_one_and_star():
    star = weighted_toy(KIND, 4, (("n000", "n001"), ("n000", "n002"), ("n000", "n003")))
    leaf = _row(star, 1)
    assert leaf["t1"] == 1.0 and leaf["terms_sum"] == 1.0          # source: one alter -> constraint = inverse degree
    centre = _row(star, 0)
    assert centre["t1"] == pytest.approx(1 / 3) and all(centre[t] == 0.0 for t in ("t2", "t4", "t5", "t6", "t7"))


def test_missing_input_blocks():
    assert P.domain_check(toy("triangle"))[0].startswith("DOMAIN_INPUT_NOT_AVAILABLE:tie_counts")


def test_oracle_and_dense_native_on_random_weighted_graphs():
    import numpy as np
    from _burt_eb20_common import load_native

    burt = load_native("native_burt_constraint_methods")
    graphs = list(random_weighted(KIND, 60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        rows = run_all(P, g)
        assert P.oracle(g, rows, P.PARAMETERS)["status"] == "PASS"
        n = g["node_count"]
        A = np.zeros((n, n))
        for (i, j), w in g["domain_inputs"][KIND]["pair_weight"].items():
            A[i, j] = A[j, i] = w
        full = burt.constraint_count(A)
        for i, r in enumerate(rows):
            if math.isnan(full[i]):
                assert r["terms_sum"] is None
            else:
                assert r["terms_sum"] == pytest.approx(full[i], abs=1e-13)


def test_determinism_and_corruption():
    g = list(random_weighted(KIND, 5, seed=13))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    g = weighted_toy(KIND, 4, (("n000", "n001", "n002"), ("n000", "n001")))
    rows = run_all(P, g)
    rows[0] = dict(rows[0], t4=rows[0]["t4"] + 1e-6)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"
