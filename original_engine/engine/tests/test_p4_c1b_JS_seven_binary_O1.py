"""P4 Lane C1b: plugin JS_seven_binary_O1 (JS26 Eq. (4), O_j = 1, binary Eq. (5); seven terms sum to Burt constraint)."""
import math
import random

import pytest

import _p4_c1b_testutil as U

JS = U.plugin("JS_seven_binary_O1")
TERMS = ("t1", "t2", "t3", "t4", "t5", "t6", "t7")


def test_interface_and_layer_domain():
    U.check_interface("JS_seven_binary_O1", ("CPC_subclass_projection", "CPC_group_projection", "citation_undirected__R1_sym_binary_or"), "one_mode_undirected", "node")
    assert JS.OUTPUT_COLUMNS == ["node_id", "degree", *TERMS, "terms_sum", "undefined_reason"]


def test_bcon26_table1_constraint_column_equals_terms_sum():
    printed = {0: .125, 1: .455, 2: .452, 3: .441, 4: .436, 5: .436, 6: .438, 7: .439}   # BCON26 Table 1, PDF p. 30
    for k, value in printed.items():
        row = U.rows_all(JS, U.one_mode_graph(U.table1_graph(k)))[0]
        assert round(row["terms_sum"], 3) == value


def test_hand_computed_toys():
    k4 = U.rows_all(JS, U.one_mode_graph({i: {j for j in range(4) if j != i} for i in range(4)}))[0]
    assert [k4[t] for t in TERMS] == pytest.approx([1 / 3, 0, 0, 12 / 27, 6 / 81, 0, 6 / 81], abs=1e-15)
    assert k4["terms_sum"] == pytest.approx(75 / 81, abs=1e-15)
    star = U.rows_all(JS, U.one_mode_graph({0: {1, 2, 3}, 1: {0}, 2: {0}, 3: {0}, 4: set()}))
    assert star[1]["t1"] == 1.0 and star[1]["terms_sum"] == 1.0          # one alter: constraint = inverse degree
    assert star[0]["t1"] == pytest.approx(1 / 3) and all(star[0][t] == 0.0 for t in ("t2", "t3", "t4", "t5", "t6", "t7"))
    iso = star[4]
    assert all(iso[t] is None for t in TERMS) and iso["terms_sum"] is None and iso["undefined_reason"] == "ISOLATE_UNDEFINED"


def _check(adj, oracle_mod, native, G=None):
    import networkx as nx

    rows = U.rows_all(JS, U.one_mode_graph(adj))
    gs = {i: set(adj[i]) for i in adj}
    for i, row in enumerate(rows):
        expected = oracle_mod.js7_bruteforce(adj, i)
        s = native.score(gs, i)
        assert [row[t] for t in TERMS] == [s[f"js{n}"] for n in range(1, 8)]          # exact port
        if expected is None:
            assert row["undefined_reason"] == "ISOLATE_UNDEFINED"
            continue
        assert [row[t] for t in TERMS] == pytest.approx(expected["terms"], abs=1e-12)
        assert row["terms_sum"] == pytest.approx(expected["constraint"], abs=1e-12)
        if G is not None:
            assert row["terms_sum"] == pytest.approx(nx.constraint(G, nodes=[i])[i], abs=1e-12)


def test_exhaustive_n_le_6_and_random_vs_formula_native_and_networkx():
    import networkx as nx

    import _p4_c1b_common as K

    oracle_mod = U.lane_c1_oracle()
    native = K.load_native("metrics_v2")
    for n in range(1, 7):
        for idx, adj in enumerate(oracle_mod.all_graphs(n)):
            if n == 6 and idx % 4:
                continue                                  # n = 6: every 4th labelled graph (8,192 graphs)
            _check(adj, oracle_mod, native)
    rng = random.Random(20261212)
    for _ in range(60):
        adj = U.random_adj(rng.randint(7, 12), rng.choice([0.2, 0.4, 0.7]), rng)
        G = nx.Graph()
        G.add_nodes_from(adj)
        G.add_edges_from((a, b) for a in adj for b in adj[a] if a < b)
        _check(adj, oracle_mod, native, G)


def test_domain_check_and_oracle_on_sidecars(tmp_path):
    rng = random.Random(14)
    for idx in range(50):
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", U.random_adj(rng.randint(2, 16), rng.choice([0.15, 0.4, 0.8]), rng))
        assert JS.domain_check(g) == []
        result = JS.oracle(g, U.rows_all(JS, g), JS.PARAMETERS)
        assert result["status"] == "PASS", result


def test_oracle_detects_corruption_and_determinism():
    g = U.one_mode_graph(U.table1_graph(3))
    rows = U.rows_all(JS, g)
    assert U.serialize(rows) == U.serialize(U.rows_all(JS, g))
    bad = [dict(r) for r in rows]
    bad[0]["t6"] += 1e-9
    assert JS.oracle(g, bad, JS.PARAMETERS)["status"] == "FAIL"
    bad = [dict(r) for r in rows]
    bad[0]["terms_sum"] = math.fsum([bad[0][t] for t in TERMS]) + 1e-9
    assert JS.oracle(g, bad, JS.PARAMETERS)["status"] == "FAIL"


def test_parity_real_window_cpc_subclass_2017_sample():
    import _p4_c1b_common as K

    g = U.real_graph("CPC_subclass_projection", "year_2017")
    assert JS.domain_check(g) == []
    gs = K.set_graph(g)
    native = K.load_native("metrics_v2")
    rng = random.Random(6)
    sample = sorted(i for i in rng.sample(range(g["node_count"]), 40) if g["degree"][i] <= 150)
    for i, row in zip(sample, JS.compute_chunk(g, sample, JS.PARAMETERS)):
        s = native.score(gs, i)
        assert [row[t] for t in TERMS] == [s[f"js{n}"] for n in range(1, 8)]
