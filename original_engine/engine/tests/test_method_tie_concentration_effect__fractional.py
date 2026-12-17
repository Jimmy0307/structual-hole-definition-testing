"""Tests for the tie_concentration_effect__fractional variant plugin (Herfindahl of fractional tie weights)."""
import math

import pytest

from _burt_test_support import load_plugin, random_weighted, run_all, serialize, toy, weighted_toy

P = load_plugin("tie_concentration_effect__fractional")
KIND = "fractional_tie_weights"

# teams: A {0,1,2}, B {0,1}, C {0,3}
TEAMS = (("n000", "n001", "n002"), ("n000", "n001"), ("n000", "n003"))


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


def test_hand_computed_toy():
    g = weighted_toy(KIND, 5, TEAMS)
    assert P.domain_check(g) == []
    rows = _by_id(run_all(P, g))
    # fractional: ego n000 weights to (n001, n002, n003) = [1.5, 0.5, 1.0]
    w = [1.5, 0.5, 1.0]
    s = sum(w)
    assert rows["n000"]["tie_concentration"] == pytest.approx(sum((x / s) ** 2 for x in w), abs=1e-15)
    assert rows["n000"]["tie_concentration"] == pytest.approx(3.5 / 9, abs=1e-15)
    assert rows["n003"]["tie_concentration"] == 1.0          # single alter -> Herfindahl 1
    iso = rows["n004"]
    assert iso["tie_concentration"] is None and iso["undefined_reason"] == "ISOLATE_UNDEFINED"


def test_star_and_k4_equal_weights_reduce_to_inverse_degree():
    star = weighted_toy(KIND, 4, (("n000", "n001"), ("n000", "n002"), ("n000", "n003")))
    assert _by_id(run_all(P, star))["n000"]["tie_concentration"] == pytest.approx(1 / 3, abs=1e-15)
    k4 = weighted_toy(KIND, 4, tuple((f"n{a:03d}", f"n{b:03d}") for a in range(4) for b in range(a + 1, 4)))
    for r in run_all(P, k4):
        assert r["tie_concentration"] == pytest.approx(1 / 3, abs=1e-15)
    path = weighted_toy(KIND, 3, (("n000", "n001"), ("n001", "n002")))
    rows = _by_id(run_all(P, path))
    assert rows["n000"]["tie_concentration"] == 1.0 and rows["n001"]["tie_concentration"] == pytest.approx(0.5, abs=1e-15)


def test_missing_weight_input_blocks_and_binary_graph_is_not_coerced():
    assert P.domain_check(toy("triangle"))[0].startswith("DOMAIN_INPUT_NOT_AVAILABLE:" + KIND)


def test_oracle_agrees_on_random_weighted_graphs():
    graphs = list(random_weighted(KIND, 60))
    assert len(graphs) >= 50
    for g in graphs:
        assert P.domain_check(g) == []
        result = P.oracle(g, run_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result


def test_full_dense_native_agreement():
    import numpy as np
    from _burt_eb20_common import load_native

    native = load_native("native_eb20_constraint_decomposition")
    for g in random_weighted(KIND, 60, seed=7):
        n = g["node_count"]
        A = np.zeros((n, n))
        for (i, j), w in g["domain_inputs"][KIND]["pair_weight"].items():
            A[i, j] = A[j, i] = w
        full = native.tie_concentration_effect(A)
        for i, row in enumerate(run_all(P, g)):
            if math.isnan(full[i]):
                assert row["tie_concentration"] is None
            else:
                assert row["tie_concentration"] == pytest.approx(full[i], abs=1e-14)


def test_determinism_parameters_and_corruption():
    g = list(random_weighted(KIND, 5, seed=11))[-1]
    assert serialize(run_all(P, g)) == serialize(run_all(P, g))
    with pytest.raises(ValueError):
        P.compute_chunk(g, [0], {**P.PARAMETERS, "tie_weight": "other"})
    g = weighted_toy(KIND, 5, TEAMS)
    rows = run_all(P, g)
    rows[0] = dict(rows[0], tie_concentration=rows[0]["tie_concentration"] + 1e-6)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "FAIL"


def test_variant_is_not_bound_to_queue_row():
    assert P.METHOD_ID == "tie_concentration_effect__fractional"
    assert P.QUEUE_BINDING is None and P.REGISTRY_METHOD_ID == "tie_concentration_effect"
