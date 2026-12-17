"""Tests for plugin bridges: hand-computed toys, >=50 random graphs vs networkx oracle, isolates, determinism."""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _bridge_cooc_testutil import make_graph, plugin, random_graph, serialize  # noqa: E402

m = plugin("bridges")

TOYS = {
    "star": ("cabd", [("c", "a"), ("c", "b"), ("c", "d")], {("c", "a"), ("c", "b"), ("c", "d")}),
    "triangle": ("abc", [("a", "b"), ("b", "c"), ("a", "c")], set()),
    "path": ("abcd", [("a", "b"), ("b", "c"), ("c", "d")], {("a", "b"), ("b", "c"), ("c", "d")}),
    "disconnected_with_isolate": ("xyzi", [("x", "y"), ("y", "z")], {("x", "y"), ("y", "z")}),
    "k4": ("abcd", [("a", "b"), ("a", "c"), ("a", "d"), ("b", "c"), ("b", "d"), ("c", "d")], set()),
    "cycle_tail": ("abcd", [("a", "b"), ("b", "c"), ("a", "c"), ("c", "d")], {("c", "d")}),
    "only_isolates": ("abc", [], set()),
}


def _rows(g):
    assert m.domain_check(g) == []
    return m.graph_level(g, m.PARAMETERS)


def test_hand_computed_toys_and_index_orientation():
    for name, (nodes, edges, expected) in TOYS.items():
        g = make_graph(list(nodes), edges)
        rows = _rows(g)
        assert {(r["node_u"], r["node_v"]) for r in rows} == expected, name  # node_u = lower index in node order
        assert m.oracle(g, rows, {})["status"] == "PASS", name


def test_isolates_never_in_bridges():
    g = make_graph(list("xyzi"), [("x", "y"), ("y", "z")])
    assert all("i" not in (r["node_u"], r["node_v"]) for r in _rows(g))


def test_random_graphs_match_oracle_and_chunk_partition():
    rng = random.Random(20261208)
    for _ in range(80):
        g = random_graph(rng)
        full = _rows(g)
        idx = list(range(g["node_count"]))
        chunked = [r for k in range(0, len(idx), 4) for r in m.compute_chunk(g, idx[k:k + 4], {})]
        assert serialize(chunked) == serialize(full)
        assert m.oracle(g, full, {})["status"] == "PASS"


def test_oracle_detects_missing_bridge_and_determinism():
    g = make_graph(list("abcd"), [("a", "b"), ("b", "c"), ("c", "d")])
    rows = _rows(g)
    assert m.oracle(g, rows[1:], {})["status"] == "FAIL"
    assert serialize(_rows(make_graph(list("abcd"), [("a", "b"), ("b", "c"), ("c", "d")]))) == serialize(rows)


def test_long_path_is_iterative():
    n = 60000
    nodes = [f"n{i:06d}" for i in range(n)]
    g = make_graph(nodes, [(nodes[i], nodes[i + 1]) for i in range(n - 1)])
    assert len(_rows(g)) == n - 1
