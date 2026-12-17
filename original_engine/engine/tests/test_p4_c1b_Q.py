"""P4 Lane C1b: plugin Q (BCON26 Sec. 5: mean of 1/c_ij over brokered pairs; undefined at P = 0)."""
import random

import pytest

import _p4_c1b_testutil as U

Q = U.plugin("Q")
REASON = "P_ZERO_NO_BROKERED_PAIRS"


def test_interface_and_layer_domain():
    U.check_interface("Q", ("CPC_subclass_projection", "CPC_group_projection", "citation_undirected__R1_sym_binary_or"), "one_mode_undirected", "node")
    assert Q.OUTPUT_COLUMNS == ["node_id", "degree", "Q", "undefined_reason"]


def test_bcon26_table1_source_example_including_undefined():
    printed = {0: 1.000, 1: .500, 2: .333, 3: .250, 4: .200, 5: .167, 6: .143, 7: None}   # Table 1, PDF p. 30
    for k, value in printed.items():
        row = U.rows_all(Q, U.one_mode_graph(U.table1_graph(k)))[0]
        if value is None:
            assert row["Q"] is None and row["undefined_reason"] == REASON
        else:
            assert round(row["Q"], 3) == value and row["undefined_reason"] is None


def test_undefined_only_at_p_zero():
    g = U.one_mode_graph({0: {1, 2, 3}, 1: {0, 2}, 2: {0, 1}, 3: {0}, 4: {5}, 5: {4}, 6: set()})
    rows = U.rows_all(Q, g)
    assert rows[0]["Q"] == pytest.approx(1.0) and rows[0]["undefined_reason"] is None   # pairs (1,3),(2,3): c = 1
    for i in (1, 2, 3, 4, 5, 6):                       # complete ego net, degree-1, isolate: P = 0 -> undefined
        assert rows[i]["Q"] is None and rows[i]["undefined_reason"] == REASON


def _check(adj, oracle_mod, native):
    rows = U.rows_all(Q, U.one_mode_graph(adj))
    gs = {i: set(adj[i]) for i in adj}
    for i, row in enumerate(rows):
        expected = oracle_mod.pq_bruteforce(adj, i)
        if expected["P"] == 0:
            assert row["Q"] is None and row["undefined_reason"] == REASON
        else:
            assert row["Q"] == pytest.approx(expected["Q"], abs=1e-12) and row["undefined_reason"] is None
        assert row["Q"] == native.score(gs, i)["Q"]


def test_exhaustive_n_le_6_and_random_vs_formula_and_native():
    import _p4_c1b_common as K

    oracle_mod = U.lane_c1_oracle()
    native = K.load_native("metrics_v2")
    for n in range(1, 7):
        for adj in oracle_mod.all_graphs(n):
            _check(adj, oracle_mod, native)
    rng = random.Random(20261211)
    for _ in range(80):
        _check(U.random_adj(rng.randint(7, 14), rng.choice([0.2, 0.4, 0.7]), rng), oracle_mod, native)


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(13)
    for idx in range(50):
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", U.random_adj(rng.randint(2, 16), rng.choice([0.15, 0.4, 0.8]), rng))
        assert Q.domain_check(g) == []
        result = Q.oracle(g, U.rows_all(Q, g), Q.PARAMETERS)
        assert result["status"] == "PASS", result


def test_oracle_detects_wrong_undefined_and_values():
    g = U.one_mode_graph(U.table1_graph(7) | {9: set()})
    rows = U.rows_all(Q, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(Q, g))
    bad = [dict(r) for r in rows]
    bad[0].update(Q=0.0, undefined_reason=None)                 # P = 0 ego coerced to 0 -> must fail
    assert Q.oracle(g, bad, Q.PARAMETERS)["status"] == "FAIL"
    g2 = U.one_mode_graph(U.table1_graph(2))
    rows2 = [dict(r) for r in U.rows_all(Q, g2)]
    rows2[0]["Q"] += 1e-6
    assert Q.oracle(g2, rows2, Q.PARAMETERS)["status"] == "FAIL"


def test_parity_real_window_cpc_subclass_2017_sample():
    import _p4_c1b_common as K

    g = U.real_graph("CPC_subclass_projection", "year_2017")
    assert Q.domain_check(g) == []
    gs = K.set_graph(g)
    native = K.load_native("metrics_v2")
    rng = random.Random(5)
    sample = sorted(i for i in rng.sample(range(g["node_count"]), 40) if g["degree"][i] <= 250)
    for i, row in zip(sample, Q.compute_chunk(g, sample, Q.PARAMETERS)):
        assert row["Q"] == native.score(gs, i)["Q"]
