"""P4 community lane: plugin HIS (Lou & Tang 2013) with the R1-Q2 analyst-defined Louvain partition.

Independent checks: literal Algorithm 1 subset enumeration on the WHOLE graph (all communities, every component at
once) vs the plugin's per-component native solve; NetworkX PageRank; exhaustive small graphs; edge cases.
"""
import itertools
import random

import numpy as np
import pytest

import _p4_c1b_testutil as U
import _p4_community_common as K

HIS = U.plugin("HIS")
TOL = 1e-10


def all_graphs(n):
    pairs = list(itertools.combinations(range(n), 2))
    for mask in range(1 << len(pairs)):
        adj = {i: set() for i in range(n)}
        for b, (u, v) in enumerate(pairs):
            if mask >> b & 1:
                adj[u].add(v)
                adj[v].add(u)
        yield adj


def disconnected_adj(rng, parts):
    adj, base = {}, 0
    for size, p in parts:
        sub = U.random_adj(size, p, rng)
        for i, nb in sub.items():
            adj[base + i] = {base + j for j in nb}
        base += size
    return adj


def nx_pagerank(graph):
    import networkx as nx

    pr = nx.pagerank(K.nx_graph(graph), alpha=.85, tol=1e-15, max_iter=10000, weight=None)
    return np.array([pr[i] for i in range(len(graph["node_ids"]))])


def whole_graph_literal(graph, labels):
    """Literal enumeration over ALL communities of the window at once (no component decomposition)."""
    A = K.csr(graph)
    member = labels[:, None] == np.arange(int(labels.max()) + 1)[None, :]
    return K.literal_his(A, member, nx_pagerank(graph), eps=0.0)[1]


def test_interface_domain_and_estimate():
    import shb_plugin as plug

    module = plug.load_plugin(U.S / "methods" / "HIS.py", U.S / "methods")
    assert module.METHOD_ID == "HIS" and plug.unit_level(module) == "node"
    assert plug.declared_layers(module) == [*K.LAYERS, "citation_undirected__R1_sym_binary_or"]  # V3.4 R12-B2
    assert plug.declared_graph_type(module) == "one_mode_undirected"
    for layer in K.LAYERS:
        assert plug.layer_domain_block(module, layer, "one_mode_undirected") is None
    for layer in ("inventor_projection", "citation_directed", "assignee_patent_incidence", "CPC_patent_incidence"):
        assert plug.layer_domain_block(module, layer, "one_mode_undirected") is not None
    for path, sha in module.SOURCE["native_code_sha256"].items():
        assert K.sha256_file(__import__("pathlib").Path(path)) == sha
    est = plug.validated_estimate(module, U.one_mode_graph(U.random_adj(12, .4, random.Random(5))))
    assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 0
    p = HIS.PARAMETERS
    assert p["alpha_i"] == 0.3 and p["partition"]["seed"] == 20261203 and p["partition"]["resolution"] == 1.0
    assert "NOT the original paper" in p["partition"]["partition_role"]


def test_exhaustive_n_le_5_vs_whole_graph_literal_enumeration():
    count = computed = 0
    for n in range(1, 6):
        for adj in all_graphs(n):
            g = U.one_mode_graph(adj)
            rows = U.rows_all(HIS, g)
            labels = np.array([r["community_id"] for r in rows])
            ref = whole_graph_literal(g, labels)
            got = np.array([r["HIS_score"] for r in rows])
            assert np.max(np.abs(got - ref)) <= TOL
            computed += sum(r["his_domain_status"] == K.HIS_STATUS_COMPUTED for r in rows)
            count += 1
    assert count == 1 + 2 + 8 + 64 + 1024 and computed > 0


def test_random_disconnected_graphs_whole_graph_equivalence_and_oracle():
    rng = random.Random(20261209)
    multi = 0
    for _ in range(40):
        parts = [(rng.randint(1, 14), rng.choice([.15, .3, .6])) for _ in range(rng.randint(1, 4))]
        g = U.one_mode_graph(disconnected_adj(rng, parts))
        rows = U.rows_all(HIS, g)
        labels = np.array([r["community_id"] for r in rows])
        if labels.max() + 1 <= 9:
            ref = whole_graph_literal(g, labels)
            assert np.max(np.abs(np.array([r["HIS_score"] for r in rows]) - ref)) <= TOL
        multi += sum(r["component_community_count"] >= 2 for r in rows)
        result = HIS.oracle(g, rows, HIS.PARAMETERS)
        assert result["status"] == "PASS", result
    assert multi > 0


def test_native_per_component_with_random_partitions_vs_literal():
    """Native solve under the per-component decomposition, arbitrary disjoint partitions inside components."""
    native = K.load_native("his_core")
    rng = random.Random(7)
    for _ in range(60):
        parts = [(rng.randint(2, 9), rng.choice([.3, .6, .9])) for _ in range(rng.randint(1, 3))]
        g = U.one_mode_graph(disconnected_adj(rng, parts))
        A = K.csr(g)
        comp, _ = K.components(A)
        labels = np.zeros(A.shape[0], dtype=np.int64)
        nxt = 0
        for c in np.unique(comp):
            idx = np.flatnonzero(comp == c)
            k = rng.randint(1, min(4, idx.size))
            labels[idx] = nxt + np.array([rng.randrange(k) for _ in idx])
            nxt += k
        labels = np.unique(labels, return_inverse=True)[1]
        auth = nx_pagerank(g)
        out = K.his_whole_graph(A, labels, auth, native.solve)
        member = labels[:, None] == np.arange(labels.max() + 1)[None, :]
        _, ref = K.literal_his(A, member, auth, eps=0.0)
        _, ind = K.independent_his(A, member, auth)
        assert np.max(np.abs(out["score"] - ref)) <= TOL
        assert np.max(np.abs(ind - ref)) <= TOL


def test_edge_cases_empty_isolates_degree_lt_2():
    empty = U.one_mode_graph({})
    assert U.rows_all(HIS, empty) == []
    assert HIS.oracle(empty, [], HIS.PARAMETERS)["status"] == "PASS"
    iso = U.one_mode_graph({0: set(), 1: set(), 2: set()})
    rows = U.rows_all(HIS, iso)
    assert all(r["HIS_score"] == 0.0 and r["his_domain_status"] == K.HIS_STATUS_ISOLATE
               and r["maximizing_subset_size"] is None for r in rows)
    assert all(abs(r["pagerank_authority"] - 1 / 3) < 1e-15 for r in rows)
    path = U.one_mode_graph({i: {j for j in (i - 1, i + 1) if 0 <= j < 8} for i in range(8)})
    rows = U.rows_all(HIS, path)
    assert HIS.oracle(path, rows, HIS.PARAMETERS)["status"] == "PASS"
    pair = U.one_mode_graph({0: {1}, 1: {0}})
    assert all(r["his_domain_status"] == K.HIS_STATUS_SINGLE and r["HIS_score"] == 0.0
               for r in U.rows_all(HIS, pair))


def test_partition_contract_hash_and_component_containment():
    rng = random.Random(3)
    for _ in range(30):
        g = U.one_mode_graph(disconnected_adj(rng, [(rng.randint(1, 20), .2) for _ in range(3)]))
        labels, receipt = K.louvain_partition(g, K.partition_spec())
        labels2, receipt2 = K.louvain_partition(g, K.partition_spec())
        assert np.array_equal(labels, labels2) and receipt["membership_sha256"] == receipt2["membership_sha256"]
        comp, _ = K.components(K.csr(g))
        K.community_component_check(labels, comp)
        firsts = [int(np.flatnonzero(labels == c)[0]) for c in range(labels.max() + 1)]
        assert firsts == sorted(firsts)
    other, _ = K.louvain_partition(g, K.partition_spec(resolution=2.0))
    assert K.partition_spec(2.0) != K.partition_spec()
    with pytest.raises(ValueError):
        K.community_component_check(np.array([0, 0]), np.array([0, 1]))


def test_oracle_detects_corruption_determinism_and_parameters():
    rng = random.Random(11)
    g = U.one_mode_graph(disconnected_adj(rng, [(14, .3), (6, .5), (1, 0)]))
    rows = U.rows_all(HIS, g)
    HIS._CACHE.clear()
    assert U.serialize(rows) == U.serialize(U.rows_all(HIS, g))
    target = next(i for i, r in enumerate(rows) if r["his_domain_status"] == K.HIS_STATUS_COMPUTED)
    for key, value in (("HIS_score", rows[target]["HIS_score"] + 1e-6), ("community_id", 99),
                       ("partition_sha256", "0" * 64), ("pagerank_authority", 0.5),
                       ("his_domain_status", K.HIS_STATUS_SINGLE)):
        bad = [dict(r) for r in rows]
        bad[target][key] = value
        assert HIS.oracle(g, bad, HIS.PARAMETERS)["status"] == "FAIL", key
    with pytest.raises(ValueError):
        HIS.compute_chunk(g, [0], {**HIS.PARAMETERS, "alpha_i": 0.4})


def test_sidecar_domain_check_oracle_and_blocks(tmp_path, monkeypatch):
    rng = random.Random(21)
    for idx in range(15):
        adj = disconnected_adj(rng, [(rng.randint(2, 12), rng.choice([.2, .5])) for _ in range(2)])
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", adj)
        assert HIS.domain_check(g) == []
        assert HIS.oracle(g, U.rows_all(HIS, g), HIS.PARAMETERS)["status"] == "PASS"
    bad = U.sidecar_one_mode(tmp_path / "inv", {0: {1}, 1: {0}}, layer="inventor_projection")
    assert HIS.domain_check(bad)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")
    assignee = U.one_mode_graph({0: {1}, 1: {0}, 2: set()}, layer="assignee_projection")
    assert HIS.domain_check(assignee) == []
    import networkx as nx
    monkeypatch.setattr(nx, "__version__", "0.0")
    assert any(f.startswith("NETWORKX_VERSION_MISMATCH") for f in HIS.domain_check(assignee))


def test_native_hash_tamper_is_detected(monkeypatch):
    path, _ = K.NATIVE["his_core"]
    monkeypatch.setitem(K.NATIVE, "his_core", (path, "0" * 64))
    assert K.native_failures() == ["NATIVE_CODE_SHA256_MISMATCH:his_core.py"]
