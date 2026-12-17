"""P4 Lane C1b: plugin P (BCON26 Sec. 5: number of absent alter-alter ties)."""
import random

import pytest

import _p4_c1b_testutil as U

P = U.plugin("P")


def test_interface_and_layer_domain():
    U.check_interface("P", ("CPC_subclass_projection", "CPC_group_projection", "citation_undirected__R1_sym_binary_or"), "one_mode_undirected", "node")
    assert P.OUTPUT_COLUMNS == ["node_id", "degree", "P"]


def test_bcon26_table1_source_example():
    expected = {0: 28, 1: 21, 2: 15, 3: 10, 4: 6, 5: 3, 6: 1, 7: 0}           # BCON26 Table 1, PDF p. 30
    for k, value in expected.items():
        row = U.rows_all(P, U.one_mode_graph(U.table1_graph(k)))[0]
        assert row["P"] == value and isinstance(row["P"], int)


def test_toys_and_boundaries():
    star = U.one_mode_graph({0: {1, 2, 3}, 1: {0}, 2: {0}, 3: {0}, 4: set()})
    rows = U.rows_all(P, star)
    assert [r["P"] for r in rows] == [3, 0, 0, 0, 0]                          # leaf and isolate: empty count 0
    k4 = U.one_mode_graph({i: {j for j in range(4) if j != i} for i in range(4)})
    assert all(r["P"] == 0 for r in U.rows_all(P, k4))


def _check_against_formula(adj, oracle_mod, native):
    g = U.one_mode_graph(adj)
    rows = U.rows_all(P, g)
    gs = {i: set(adj[i]) for i in adj}
    for i, row in enumerate(rows):
        assert row["P"] == oracle_mod.pq_bruteforce(adj, i)["P"]
        assert row["P"] == native.score(gs, i)["P"]


def test_exhaustive_n_le_6_and_random_vs_formula_and_native():
    import _p4_c1b_common as K

    oracle_mod = U.lane_c1_oracle()
    native = K.load_native("metrics_v2")
    count = 0
    for n in range(1, 7):
        for adj in oracle_mod.all_graphs(n):
            _check_against_formula(adj, oracle_mod, native)
            count += 1
    rng = random.Random(20261209)
    for _ in range(80):
        _check_against_formula(U.random_adj(rng.randint(7, 14), rng.choice([0.2, 0.4, 0.7]), rng), oracle_mod, native)
    assert count == 33867


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(11)
    for idx in range(50):
        adj = U.random_adj(rng.randint(2, 16), rng.choice([0.15, 0.4, 0.8]), rng)
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", adj)
        assert P.domain_check(g) == []
        result = P.oracle(g, U.rows_all(P, g), P.PARAMETERS)
        assert result["status"] == "PASS", result
    bad = U.sidecar_one_mode(tmp_path / "inv", {0: {1}, 1: {0}}, layer="inventor_projection")
    assert P.domain_check(bad)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")


def test_oracle_detects_corruption_and_determinism():
    g = U.one_mode_graph(U.table1_graph(2))
    rows = U.rows_all(P, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(P, g))
    bad = [dict(r) for r in rows]
    bad[0]["P"] += 1
    assert P.oracle(g, bad, P.PARAMETERS)["status"] == "FAIL"
    with pytest.raises(ValueError):
        P.compute_chunk(g, [0], {"formula_version": "other"})


def test_parity_real_window_cpc_subclass_2017():
    import _p4_c1b_common as K

    g = U.real_graph("CPC_subclass_projection", "year_2017")
    assert P.domain_check(g) == []
    rows = U.rows_all(P, g)
    native = K.load_native("metrics_v2")
    gs = K.set_graph(g)
    rng = random.Random(3)
    sample = sorted(set(rng.sample(range(len(rows)), 60)) | set(sorted(range(len(rows)), key=lambda i: -g["degree"][i])[:3]))
    for i in sample:
        assert rows[i]["P"] == native.score(gs, i)["P"]
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "PASS"
