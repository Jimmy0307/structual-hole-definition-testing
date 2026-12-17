"""P4 lane descbetw: descriptive CONTROL variables (decision R2-Q1): degree, density (ego density), clustering_closure
(local clustering), open_triads (ego-centred open wedges), strength (frozen native count weight).

Parity stated in advance: every descriptive value is an integer or a ratio of two exact integers, so values must be
BIT-IDENTICAL to the NetworkX reference, the native metrics_v2.score and the independent scipy count (tolerance 0)."""
import math
import random

import pytest

import _p4_c1b_testutil as U
import _p4_descbetw_testutil as T

DEG, DEN, CLU, OPN, STR = (U.plugin(m) for m in ("degree", "density", "clustering_closure", "open_triads", "strength"))
CPC = ("CPC_subclass_projection", "CPC_group_projection")
DESC = (DEG, DEN, CLU, OPN)


def test_interfaces_layers_and_control_role():
    T.check_interface("degree", CPC)
    T.check_interface("density", ("assignee_projection", *CPC))
    T.check_interface("clustering_closure", CPC)
    T.check_interface("open_triads", CPC)
    T.check_interface("strength", ("assignee_projection", *CPC))
    for p in (*DESC, STR):
        assert p.PARAMETERS["analysis_role"] == "CONTROL_VARIABLE_DESCRIPTIVE_NOT_STRUCTURAL_HOLE_MEASURE"
        assert p.SOURCE["analysis_role"] == p.PARAMETERS["analysis_role"]
        assert p.SOURCE["definition"] and p.SOURCE["applies_to_network_types"]
        for layer in ("CPC_patent_incidence", "assignee_patent_incidence"):     # bipartite not declared (R2-Q1(6))
            assert layer not in p.DOMAIN["network_layers"]


def _nx_expect(adj):
    import networkx as nx

    G = nx.Graph()
    G.add_nodes_from(range(len(adj)))
    G.add_edges_from((a, b) for a in adj for b in adj[a] if a < b)
    clus = nx.clustering(G)
    out = {}
    for v in range(len(adj)):
        alters = sorted(adj[v])
        k = len(alters)
        sub = G.subgraph(alters)
        out[v] = {"k": k, "t": sub.number_of_edges(), "clus": clus[v],
                  "dens": nx.density(sub) if k > 1 else None, "open": math.comb(k, 2) - sub.number_of_edges()}
    return out


def _check_graph(adj, native):
    g = U.one_mode_graph(adj)
    rows = {p.METHOD_ID: U.rows_all(p, g) for p in DESC}
    ref = _nx_expect(adj)
    gs = {i: set(adj[i]) for i in adj}
    for v in range(len(adj)):
        r, s = ref[v], native.score(gs, v)
        assert rows["degree"][v]["degree"] == r["k"] == s["degree"]
        d, c, o = rows["density"][v], rows["clustering_closure"][v], rows["open_triads"][v]
        if r["k"] >= 2:
            assert d["ego_density"] == r["dens"] == c["clustering_local"] == r["clus"] == s["closure"]   # R2-Q1(2)
            assert c["clustering_networkx_convention"] == r["clus"] and d["undefined_reason"] is None
        else:                                                                                         # R2-Q1(3)
            assert d["ego_density"] is None and c["clustering_local"] is None and s["closure"] is None
            assert c["clustering_networkx_convention"] == 0.0 == r["clus"]
            assert d["undefined_reason"] == c["undefined_reason"] == "DEGREE_LT_2_DENOMINATOR_C(k,2)_ZERO_UNDEFINED"
        assert o["open_triads"] == r["open"] == s["P"] and d["ties_among_alters"] == r["t"]


def test_exhaustive_n_le_6_and_random_vs_networkx_and_native():
    import _p4_descbetw_common as D

    native = D.load_native("metrics_v2")
    oracle_mod = U.lane_c1_oracle()
    count = 0
    for n in range(1, 7):
        for adj in oracle_mod.all_graphs(n):
            _check_graph(adj, native)
            count += 1
    rng = random.Random(20261209)
    for _ in range(60):
        _check_graph(U.random_adj(rng.randint(7, 25), rng.choice([0.05, 0.2, 0.5, 0.9]), rng), native)
    assert count == 33867


def test_boundaries_isolates_degree1_disconnected_empty():
    adj = {0: {1, 2}, 1: {0}, 2: {0}, 3: set(), 4: {5}, 5: {4}, 6: {7, 8}, 7: {6, 8}, 8: {6, 7}}   # star, isolate, K2, K3
    g = U.one_mode_graph(adj)
    deg, den, clu, opn = (U.rows_all(p, g) for p in DESC)
    assert [r["degree"] for r in deg] == [2, 1, 1, 0, 1, 1, 2, 2, 2]
    assert den[0]["ego_density"] == 0.0 and den[6]["ego_density"] == 1.0                     # real zero vs one
    assert den[3]["ego_density"] is None and den[1]["ego_density"] is None                   # null, not zero
    assert clu[3]["clustering_local"] is None and clu[3]["clustering_networkx_convention"] == 0.0
    assert [r["open_triads"] for r in opn] == [1, 0, 0, 0, 0, 0, 0, 0, 0]
    empty = U.one_mode_graph({})
    for p in DESC:
        assert U.rows_all(p, empty) == []
        assert p.oracle(empty, [], p.PARAMETERS)["status"] == "PASS"


def test_domain_check_and_oracle_on_sidecars_and_corruption(tmp_path):
    rng = random.Random(11)
    for idx in range(25):
        adj = U.random_adj(rng.randint(2, 18), rng.choice([0.1, 0.4, 0.8]), rng)
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", adj)
        for p in DESC:
            assert p.domain_check(g) == []
            res = p.oracle(g, U.rows_all(p, g), p.PARAMETERS)
            assert res["status"] == "PASS", (p.METHOD_ID, res)
            assert res["details"]["density_clustering_parity_failures"] == 0
    inv = U.sidecar_one_mode(tmp_path / "inv", {0: {1}, 1: {0}}, layer="inventor_projection")
    for p in DESC:
        assert p.domain_check(inv)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")
    g = U.one_mode_graph(U.table1_graph(2))
    for p, key, bump in ((DEG, "degree", 1), (DEN, "ego_density", 0.01), (CLU, "clustering_local", 0.01),
                         (OPN, "open_triads", 1)):
        rows = U.rows_all(p, g)
        assert U.serialize(rows) == U.serialize(U.rows_all(p, g))                           # deterministic
        bad = [dict(r) for r in rows]
        bad[0][key] = bad[0][key] + bump
        assert p.oracle(g, bad, p.PARAMETERS)["status"] == "FAIL"
        with pytest.raises(ValueError):
            p.compute_chunk(g, [0], {**p.PARAMETERS, "analysis_role": "STRUCTURAL_HOLE"})
    rows = U.rows_all(CLU, g)
    rows[1] = {**rows[1], "clustering_local": rows[1]["clustering_networkx_convention"]}
    star = U.one_mode_graph({0: {1}, 1: {0}, 2: set()})
    srows = U.rows_all(CLU, star)
    srows[2] = {**srows[2], "clustering_local": 0.0}                                          # null replaced by 0
    assert CLU.oracle(star, srows, CLU.PARAMETERS)["status"] == "FAIL"


def test_strength_counts_isolates_and_frozen_column(tmp_path):
    adj = {0: {1, 2}, 1: {0, 2}, 2: {0, 1, 3}, 3: {2}, 4: set()}
    counts = {(0, 1): 3, (0, 2): 1, (1, 2): 7, (2, 3): 2}
    g = STR.attach_domain_inputs(T.sidecar_counts(tmp_path / "w", adj, counts), "year_2016")
    assert STR.domain_check(g) == []
    rows = U.rows_all(STR, g)
    assert [r["strength"] for r in rows] == [4, 10, 10, 2, 0] and all(isinstance(r["strength"], int) for r in rows)
    assert STR.oracle(g, rows, STR.PARAMETERS)["status"] == "PASS"
    bad = [dict(r) for r in rows]
    bad[4]["strength"] = 1
    assert STR.oracle(g, bad, STR.PARAMETERS)["status"] == "FAIL"
    drift = STR.attach_domain_inputs(T.sidecar_counts(tmp_path / "d", adj, counts, strength_override={0: 5}), "year_2016")
    assert any(f.startswith("DOMAIN_INPUT_CHECK_FAIL") for f in STR.domain_check(drift))      # frozen column disagrees
    rng = random.Random(4)
    for idx in range(15):
        adj = U.random_adj(rng.randint(2, 15), 0.4, rng)
        counts = {(a, b): rng.randint(1, 9) for a in adj for b in adj[a] if a < b}
        g = STR.attach_domain_inputs(T.sidecar_counts(tmp_path / f"r{idx}", adj, counts), "year_2016")
        assert STR.oracle(g, U.rows_all(STR, g), STR.PARAMETERS)["status"] == "PASS"


def test_strength_not_on_incidence_and_needs_weights(tmp_path):
    g = U.sidecar_two_mode(tmp_path / "inc", {"a": {1, 2}, "b": {2}})
    assert STR.domain_check(g)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")
    bare = U.sidecar_one_mode(tmp_path / "bare", {0: {1}, 1: {0}})
    assert any(f.startswith("DOMAIN_INPUT_NOT_AVAILABLE") for f in STR.domain_check(bare))


@pytest.mark.parametrize("method", ["degree", "density", "clustering_closure", "open_triads"])
def test_real_window_cpc_subclass_2017(method):
    p = U.plugin(method)
    g = U.real_graph("CPC_subclass_projection", "year_2017")
    assert p.domain_check(g) == []
    res = p.oracle(g, U.rows_all(p, g), p.PARAMETERS)
    assert res["status"] == "PASS" and res["checked_units"] >= 664, res


def test_real_window_density_parity_and_strength_cpc_subclass_2016():
    g = U.real_graph("CPC_subclass_projection", "year_2016")
    den, clu = U.rows_all(DEN, g), U.rows_all(CLU, g)
    assert all(a["ego_density"] == b["clustering_local"] for a, b in zip(den, clu))           # R2-Q1(2) full parity
    gw = STR.attach_domain_inputs(g, "year_2016")
    assert STR.domain_check(gw) == []
    assert STR.oracle(gw, U.rows_all(STR, gw), STR.PARAMETERS)["status"] == "PASS"


def test_real_assignee_year_2016_density_and_strength():
    g = T.assignee_graph("year_2016")
    assert DEN.domain_check(g) == []
    res = DEN.oracle(g, U.rows_all(DEN, g), DEN.PARAMETERS)
    assert res["status"] == "PASS", res
    gw = STR.attach_domain_inputs(g, "year_2016")
    assert STR.domain_check(gw) == []
    res = STR.oracle(gw, U.rows_all(STR, gw), STR.PARAMETERS)
    assert res["status"] == "PASS" and res["details"]["frozen_column_mismatches"] == 0, res


def test_open_triads_equals_degree_choose_2_minus_ties_identity():
    rng = random.Random(9)
    adj = U.random_adj(30, 0.3, rng)
    g = U.one_mode_graph(adj)
    for o, d in zip(U.rows_all(OPN, g), U.rows_all(DEN, g)):
        assert o["open_triads"] == d["alter_pairs"] - d["ties_among_alters"]
