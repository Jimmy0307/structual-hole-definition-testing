"""P4 Lane C1b: plugin PQ (BCON26 Sec. 5: sum of 1/c_ij over ego's brokered pairs, whole-network c_ij)."""
import random

import pytest

import _p4_c1b_testutil as U

PQ = U.plugin("PQ")


def test_interface_and_layer_domain():
    U.check_interface("PQ", ("CPC_subclass_projection", "CPC_group_projection", "citation_undirected__R1_sym_binary_or"), "one_mode_undirected", "node")
    assert PQ.OUTPUT_COLUMNS == ["node_id", "degree", "PQ"]


def test_bcon26_table1_source_example():
    exact = {0: 28.0, 1: 10.5, 2: 5.0, 3: 2.5, 4: 1.2, 5: 0.5, 6: 1 / 7, 7: 0.0}   # Table 1 (printed 1 dp), PDF p. 30
    printed = {0: 28.0, 1: 10.5, 2: 5.0, 3: 2.5, 4: 1.2, 5: 0.5, 6: 0.1, 7: 0.0}
    for k in exact:
        row = U.rows_all(PQ, U.one_mode_graph(U.table1_graph(k)))[0]
        assert row["PQ"] == pytest.approx(exact[k], abs=1e-14)
        assert round(row["PQ"], 1) == printed[k]


def test_two_step_betweenness_identity_and_whole_network_c():
    # path a-ego-b plus an outside common neighbour w of a and b: c_ab = 2 (ego + w) -> PQ = 1/2
    adj = {0: {1, 2}, 1: {0, 3}, 2: {0, 3}, 3: {1, 2}}
    assert U.rows_all(PQ, U.one_mode_graph(adj))[0]["PQ"] == 0.5
    star = U.one_mode_graph({0: {1, 2, 3}, 1: {0}, 2: {0}, 3: {0}, 4: set()})
    assert [r["PQ"] for r in U.rows_all(PQ, star)] == [3.0, 0.0, 0.0, 0.0, 0.0]


def _check(adj, oracle_mod, native):
    rows = U.rows_all(PQ, U.one_mode_graph(adj))
    gs = {i: set(adj[i]) for i in adj}
    for i, row in enumerate(rows):
        assert row["PQ"] == pytest.approx(oracle_mod.pq_bruteforce(adj, i)["PQ"], abs=1e-12)
        assert row["PQ"] == pytest.approx(oracle_mod.two_step_betweenness(adj, i), abs=1e-12)
        assert row["PQ"] == native.score(gs, i)["PQ"]                         # exact port: bit-identical


def test_exhaustive_n_le_6_and_random_vs_formula_and_native():
    import _p4_c1b_common as K

    oracle_mod = U.lane_c1_oracle()
    native = K.load_native("metrics_v2")
    for n in range(1, 7):
        for adj in oracle_mod.all_graphs(n):
            _check(adj, oracle_mod, native)
    rng = random.Random(20261210)
    for _ in range(80):
        _check(U.random_adj(rng.randint(7, 14), rng.choice([0.2, 0.4, 0.7]), rng), oracle_mod, native)


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(12)
    for idx in range(50):
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", U.random_adj(rng.randint(2, 16), rng.choice([0.15, 0.4, 0.8]), rng),
                               layer=rng.choice(["CPC_subclass_projection", "CPC_group_projection"]))
        assert PQ.domain_check(g) == []
        result = PQ.oracle(g, U.rows_all(PQ, g), PQ.PARAMETERS)
        assert result["status"] == "PASS", result


def test_oracle_detects_corruption_and_determinism():
    g = U.one_mode_graph(U.table1_graph(1))
    rows = U.rows_all(PQ, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(PQ, g))
    bad = [dict(r) for r in rows]
    bad[0]["PQ"] *= 1 + 1e-6
    assert PQ.oracle(g, bad, PQ.PARAMETERS)["status"] == "FAIL"


def test_parity_real_window_cpc_subclass_2017_sample():
    import _p4_c1b_common as K

    g = U.real_graph("CPC_subclass_projection", "year_2017")
    assert PQ.domain_check(g) == []
    gs = K.set_graph(g)
    native = K.load_native("metrics_v2")
    rng = random.Random(4)
    sample = sorted(i for i in rng.sample(range(g["node_count"]), 40) if g["degree"][i] <= 250)
    rows = PQ.compute_chunk(g, sample, PQ.PARAMETERS)
    for i, row in zip(sample, rows):
        assert row["PQ"] == native.score(gs, i)["PQ"]
