"""P4 lane descbetw: global_betweenness_approximate (decision R2-Q3).

Parity stated in advance: the plugin must equal NetworkX 3.6.1 betweenness_centrality(G, k, seed=42) (raw and
normalized) to relative 1e-9 on every node, equal exact Freeman betweenness when k = n, reproduce the pivot list and
sample hash bit-identically, and satisfy the Brandes distance identity to relative 1e-9."""
import random

import pytest

import _p4_c1b_testutil as U
import _p4_descbetw_testutil as T

P = U.plugin("global_betweenness_approximate")


def _nx(adj):
    import networkx as nx

    G = nx.Graph()
    G.add_nodes_from(range(len(adj)))
    G.add_edges_from((a, b) for a in adj for b in adj[a] if a < b)
    return G


def _fresh():
    P._CACHE.update(key=None, value=None)


def test_interface_and_separate_method_id():
    m = T.check_interface("global_betweenness_approximate",
                          ("assignee_projection", "CPC_subclass_projection", "CPC_group_projection"))
    assert m.METHOD_ID != "global_betweenness_exact"
    assert m.PARAMETERS["seed"] == 42 and m.PARAMETERS["pivot_cap"] == 1000 and m.PARAMETERS["weight"] is None
    assert m.PARAMETERS["networkx_version"] == "3.6.1"
    assert "analysis_role" not in m.PARAMETERS


def test_exhaustive_n_le_6_equals_exact_freeman():
    import networkx as nx

    count = 0
    for n in range(1, 7):
        for adj in U.lane_c1_oracle().all_graphs(n):
            _fresh()
            g = U.one_mode_graph(adj)
            rows = U.rows_all(P, g)
            ref = nx.betweenness_centrality(_nx(adj), normalized=False)
            refn = nx.betweenness_centrality(_nx(adj), normalized=True)
            for i in range(n):
                assert abs(rows[i]["betweenness_estimate"] - ref[i]) <= 1e-12
                assert abs(rows[i]["betweenness_estimate_normalized"] - refn[i]) <= 1e-12
            count += 1
    assert count == 33867


def test_sampled_estimator_equals_networkx_seed42(monkeypatch):
    import networkx as nx

    B = P.B                                    # the plugin's own helper module object (harness loader)

    rng = random.Random(3)
    for trial in range(12):
        n = rng.randint(30, 90)
        adj = U.random_adj(n, rng.choice([0.04, 0.08, 0.2]), rng)
        cap = rng.choice([2, 7, 20])
        monkeypatch.setattr(B, "PIVOT_CAP", cap)
        monkeypatch.setattr(B.canonical_pivots, "__defaults__", (cap, 42))
        _fresh()
        g = U.one_mode_graph(adj)
        rows = U.rows_all(P, g)
        ref = nx.betweenness_centrality(_nx(adj), k=cap, normalized=False, seed=42)
        refn = nx.betweenness_centrality(_nx(adj), k=cap, normalized=True, seed=42)
        for i in range(n):
            assert abs(rows[i]["betweenness_estimate"] - ref[i]) <= 1e-9 * max(1.0, ref[i])
            assert abs(rows[i]["betweenness_estimate_normalized"] - refn[i]) <= 1e-9 * max(1.0, refn[i])
        assert sum(r["is_pivot"] for r in rows) == cap


def test_boundaries_and_zero_reasons():
    _fresh()
    adj = {0: {1}, 1: {0, 2}, 2: {1}, 3: set(), 4: {5}, 5: {4}}                  # path, isolate, K2
    rows = U.rows_all(P, U.one_mode_graph(adj))
    assert rows[1]["betweenness_estimate"] == 1.0
    assert rows[3]["estimate_zero_reason"] == "STRUCTURAL_ZERO_DEGREE_LE_1"
    assert rows[0]["component_size"] == 3 and rows[3]["component_size"] == 1
    _fresh()
    assert U.rows_all(P, U.one_mode_graph({})) == []
    assert P.oracle(U.one_mode_graph({}), [], P.PARAMETERS)["status"] == "PASS"
    _fresh()
    cyc = {i: {(i - 1) % 4, (i + 1) % 4} for i in range(4)}
    rows = U.rows_all(P, U.one_mode_graph(cyc))
    assert all(r["estimate_zero_reason"] is None for r in rows)


def test_sampling_zero_reason_on_disconnected(monkeypatch):
    B = P.B                                    # the plugin's own helper module object (harness loader)

    monkeypatch.setattr(B.canonical_pivots, "__defaults__", (2, 42))
    _fresh()
    adj = {i: set() for i in range(20)}
    for a, b in ((0, 1), (1, 2), (3, 4), (4, 5), (6, 7), (7, 8)):
        adj[a].add(b)
        adj[b].add(a)
    rows = U.rows_all(P, U.one_mode_graph(adj))
    reasons = {r["estimate_zero_reason"] for r in rows if r["degree"] == 2}
    assert "SAMPLING_ZERO_COMPONENT_WITHOUT_PIVOT" in reasons


def test_oracle_pass_and_corruption_on_sidecars(tmp_path):
    rng = random.Random(8)
    for idx in range(10):
        _fresh()
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", U.random_adj(rng.randint(3, 40), rng.choice([0.05, 0.2]), rng))
        assert P.domain_check(g) == []
        rows = U.rows_all(P, g)
        res = P.oracle(g, rows, P.PARAMETERS)
        assert res["status"] == "PASS", res
        assert res["details"]["pivots_reproduced"] and res["details"]["networkx_full_parity"]
    bad = [dict(r) for r in rows]
    j = max(range(len(bad)), key=lambda i: bad[i]["degree"])
    bad[j]["betweenness_estimate"] += 0.5
    assert P.oracle(g, bad, P.PARAMETERS)["status"] == "FAIL"
    bad = [dict(r) for r in rows]
    bad[j]["pivot_dependency_sum"] += 1.0
    bad[j]["betweenness_estimate"] = None
    assert P.oracle(g, bad, P.PARAMETERS)["status"] == "FAIL"
    inc = U.sidecar_two_mode(tmp_path / "inc", {"a": {1, 2}, "b": {2}})
    assert P.domain_check(inc)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")
    with pytest.raises(ValueError):
        P.compute_chunk(g, [0], {**P.PARAMETERS, "seed": 7})


def test_real_window_cpc_subclass_2017_exact_k_equals_n():
    _fresh()
    g = U.real_graph("CPC_subclass_projection", "year_2017")
    rows = U.rows_all(P, g)
    res = P.oracle(g, rows, P.PARAMETERS)
    assert res["status"] == "PASS" and res["details"]["exact_all_sources"], res
    assert res["details"]["native_freeman_max_rel_error"] <= 1e-9


def test_real_assignee_year_2016_sampled_pivot_coverage():
    _fresh()
    g = T.assignee_graph("year_2016")
    rows = U.rows_all(P, g)
    res = P.oracle(g, rows, P.PARAMETERS)
    assert res["status"] == "PASS", res
    cov = res["details"]["pivot_coverage"]
    assert res["details"]["k"] == 1000 and cov["components"] > 1
    assert len(res["details"]["pivot_ids"]) == 1000
