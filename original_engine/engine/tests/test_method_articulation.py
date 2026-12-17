"""Tests for plugin articulation: hand-computed toys, >=50 random graphs vs networkx oracle, isolates, determinism."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bridge_cooc_testutil import make_graph, plugin, random_graph, serialize  # noqa: E402

m = plugin("articulation")

TOYS = {
    # name: (nodes, edges, expected articulation vertices)
    "star": ("cabd", [("c", "a"), ("c", "b"), ("c", "d")], {"c"}),
    "triangle": ("abc", [("a", "b"), ("b", "c"), ("a", "c")], set()),
    "path": ("abcd", [("a", "b"), ("b", "c"), ("c", "d")], {"b", "c"}),
    "disconnected_with_isolate": ("xyzi", [("x", "y"), ("y", "z")], {"y"}),
    "k4": ("abcd", [("a", "b"), ("a", "c"), ("a", "d"), ("b", "c"), ("b", "d"), ("c", "d")], set()),
    "cycle_tail": ("abcd", [("a", "b"), ("b", "c"), ("a", "c"), ("c", "d")], {"c"}),
    "single_edge": ("ab", [("a", "b")], set()),
    "only_isolates": ("abc", [], set()),
}


def _run(g):
    assert m.domain_check(g) == []
    return m.compute_chunk(g, list(range(g["node_count"])), m.PARAMETERS)


def test_hand_computed_toys():
    for name, (nodes, edges, expected) in TOYS.items():
        g = make_graph(list(nodes), edges)
        rows = _run(g)
        assert [r["node_id"] for r in rows] == list(nodes), name
        assert {r["node_id"] for r in rows if r["is_articulation"]} == expected, name
        assert m.oracle(g, rows, m.PARAMETERS)["status"] == "PASS", name


def test_isolates_and_degree_one_are_not_articulation():
    g = make_graph(list("xyzi"), [("x", "y"), ("y", "z")])
    rows = {r["node_id"]: r for r in _run(g)}
    assert rows["i"]["is_articulation"] is False and rows["i"]["degree"] == 0
    assert rows["x"]["is_articulation"] is False and rows["x"]["degree"] == 1


def test_random_graphs_match_oracle_and_chunking():
    rng = random.Random(20261208)
    for _ in range(80):
        g = random_graph(rng)
        full = _run(g)
        idx = list(range(g["node_count"]))
        chunked = [r for k in range(0, len(idx), 4) for r in m.compute_chunk(g, idx[k:k + 4], {})]
        assert serialize(chunked) == serialize(full)
        assert m.oracle(g, full, {})["status"] == "PASS"
        assert m.graph_level(g, {}) is None


def test_oracle_detects_corruption_and_determinism():
    g = make_graph(list("abcd"), [("a", "b"), ("b", "c"), ("c", "d")])
    rows = _run(g)
    bad = [{**rows[0], "is_articulation": not rows[0]["is_articulation"]}] + rows[1:]
    assert m.oracle(g, bad, {})["status"] == "FAIL"
    g2 = make_graph(list("abcd"), [("a", "b"), ("b", "c"), ("c", "d")])
    assert serialize(_run(g2)) == serialize(rows)


def test_domain_rejects_self_loop_and_directed():
    g = make_graph(list("ab"), [("a", "b")])
    assert "DIRECTED_GRAPH_NOT_IN_DOMAIN" in m.domain_check({**g, "directed": True})
    loop = {**g, "adjacency": ((0, 1), (0,)), "degree": (2, 1)}
    assert m.domain_check(loop)


def test_long_path_is_iterative():
    n = 60000
    nodes = [f"n{i:06d}" for i in range(n)]
    g = make_graph(nodes, [(nodes[i], nodes[i + 1]) for i in range(n - 1)])
    rows = _run(g)
    assert sum(r["is_articulation"] for r in rows) == n - 2
