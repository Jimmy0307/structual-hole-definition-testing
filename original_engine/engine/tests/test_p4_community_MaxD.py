"""P4 community lane (V3.2 staging): MaxD_objective_restricted -- restricted Lou & Tang 2013 Eq.7 evaluator with the
researcher-accepted deletion set ANALYST_DEFINED_DELETION_SET_K1 (V_SH = {v}, k = 1; RESEARCHER_DECISIONS_P4 A2) on
the R1-Q2 Louvain partition.  Independent check: brute-force multiway minimum cut by edge-subset enumeration
(Definition 3, PDF p.5) before and after deleting each node.

Loads the plugin from its staging path (or, after promotion, from methods/) through the real harness loader."""
import itertools
import random
import sys
from pathlib import Path

import pytest


def _root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "harness" / "shb_plugin.py").is_file():
            return parent
    raise RuntimeError("supervisor root not found")


S = _root()
for _p in (S / "tests", S / "methods", S / "harness"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

import _p4_c1b_testutil as U  # noqa: E402
import _p4_community_common as K  # noqa: E402
import shb_plugin as plug  # noqa: E402

_STAGED = Path(__file__).resolve().parents[1] / "methods" / "MaxD_objective_restricted.py"
PLUGIN_PATH = _STAGED if _STAGED.is_file() else S / "methods" / "MaxD_objective_restricted.py"
M = plug.load_plugin(PLUGIN_PATH, S / "methods")
LABEL = "ANALYST_DEFINED_DELETION_SET_K1"


def all_graphs(n):
    pairs = list(itertools.combinations(range(n), 2))
    for mask in range(1 << len(pairs)):
        adj = {i: set() for i in range(n)}
        for b, (u, v) in enumerate(pairs):
            if mask >> b & 1:
                adj[u].add(v)
                adj[v].add(u)
        yield adj


def min_cut_bruteforce(nodes, edges, label):
    """Smallest edge set whose removal leaves no path between nodes of different communities."""
    edges = list(edges)
    for size in range(len(edges) + 1):
        for cut in itertools.combinations(range(len(edges)), size):
            cut = set(cut)
            parent = {v: v for v in nodes}

            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x
            for k, (u, v) in enumerate(edges):
                if k not in cut:
                    parent[find(u)] = find(v)
            roots = {}
            if all(roots.setdefault(find(v), label[v]) == label[v] for v in nodes):
                return size
    raise AssertionError


def rows_all(graph):
    return M.compute_chunk(graph, list(range(graph["node_count"])), M.PARAMETERS)


def test_interface_scope_and_k1_label():
    assert M.METHOD_ID == "MaxD_objective_restricted" and plug.unit_level(M) == "node"
    assert plug.declared_layers(M) == list(K.LAYERS)
    est = plug.validated_estimate(M, U.one_mode_graph(U.random_adj(12, .4, random.Random(5))))
    assert est["est_seconds"] > 0
    text = M.PARAMETERS["scope_disclaimer"]
    assert "NOT full MaxD" in text and "NOT a top-k optimizer" in text and "NOT Algorithm 2" in text
    assert M.PARAMETERS["deletion_set_label"] == LABEL and "A2" in M.PARAMETERS["deletion_set_decision"]
    assert "PENDING" not in str(M.PARAMETERS)
    assert "deletion_set_label" in M.OUTPUT_COLUMNS


def test_exhaustive_n_le_5_vs_bruteforce_multiway_min_cut():
    count = 0
    for n in range(1, 6):
        for adj in all_graphs(n):
            g = U.one_mode_graph(adj)
            rows = rows_all(g)
            label = {i: r["community_id"] for i, r in enumerate(rows)}
            edges = [(u, v) for u in adj for v in adj[u] if u < v]
            before = min_cut_bruteforce(list(adj), edges, label)
            for v, row in enumerate(rows):
                rest = [x for x in adj if x != v]
                after = min_cut_bruteforce(rest, [e for e in edges if v not in e], label)
                assert (row["MC_before"], row["MC_after_deletion"], row["Q_decrease"]) == (before, after, before - after)
                assert row["deletion_set_label"] == LABEL
            count += 1
    assert count == 1099


def test_random_disconnected_oracle_and_corruption(tmp_path):
    rng = random.Random(5)
    for idx in range(25):
        adj = U.random_adj(rng.randint(1, 30), rng.choice([.05, .15, .4]), rng)
        g = U.sidecar_one_mode(tmp_path / f"g{idx}", adj)
        assert M.domain_check(g) == []
        rows = rows_all(g)
        assert M.oracle(g, rows, M.PARAMETERS)["status"] == "PASS"
    target = max(range(len(rows)), key=lambda i: rows[i]["degree"])
    for key in ("Q_decrease", "MC_before", "MC_after_deletion", "community_id"):
        bad = [dict(r) for r in rows]
        bad[target][key] += 1
        assert M.oracle(g, bad, M.PARAMETERS)["status"] == "FAIL", key
    bad = [dict(r) for r in rows]
    bad[target]["deletion_set_label"] = "TOP_K"
    assert M.oracle(g, bad, M.PARAMETERS)["status"] == "FAIL"
    with pytest.raises(ValueError):
        M.compute_chunk(g, [0], {**M.PARAMETERS, "deletion_set_label": "TOP_K"})
    blocked = U.sidecar_one_mode(tmp_path / "inv", {0: {1}, 1: {0}}, layer="inventor_projection")
    assert M.domain_check(blocked)[0].startswith("DOMAIN_LAYER_NOT_APPLICABLE")


def test_edge_cases_and_determinism():
    empty = U.one_mode_graph({})
    assert rows_all(empty) == [] and M.oracle(empty, [], M.PARAMETERS)["status"] == "PASS"
    iso = U.one_mode_graph({0: set(), 1: set()})
    assert [(r["MC_before"], r["Q_decrease"]) for r in rows_all(iso)] == [(0, 0), (0, 0)]
    g = U.one_mode_graph(U.random_adj(25, .2, random.Random(1)))
    rows = rows_all(g)
    M._CACHE.clear()
    assert U.serialize(rows) == U.serialize(rows_all(g))
    assert all(r["Q_decrease"] <= r["degree"] for r in rows)
    assert len({r["partition_sha256"] for r in rows}) == 1
