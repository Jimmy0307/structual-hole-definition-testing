"""Shared parametrised checks for the five van Eck co-occurrence plugins (hand-computed values in each test file)."""
from __future__ import annotations

import math
import random

import pytest

from _bridge_cooc_testutil import cooc_graph, make_graph, plugin, random_patents, serialize

TRIANGLE = ([{"A", "B", "C"}, {"A", "B"}, {"A"}], 10)          # s=(3,2,1); c_AB=2, c_AC=1, c_BC=1
STAR = ([{"X", "L1"}, {"X", "L2"}, {"X", "L3"}, {"I"}], 5)    # s_X=3, leaves 1, isolate I
PATH = ([{"A", "B"}, {"B", "C"}], 4)                          # s=(1,2,1)
K4 = ([{"A", "B", "C", "D"}], 2)                              # s=1, c=1


def values(method_id, case):
    m = plugin(method_id)
    g = cooc_graph(*case)
    assert m.domain_check(g) == []
    rows = m.graph_level(g, m.PARAMETERS)
    assert list(rows[0].keys()) == m.OUTPUT_COLUMNS if rows else True
    return {(r["node_a"], r["node_b"]): r["value"] for r in rows}, rows, g


def run_common_suite(method_id, expected):
    m = plugin(method_id)
    for name, case in (("triangle", TRIANGLE), ("star", STAR), ("path", PATH), ("k4", K4)):
        got, rows, g = values(method_id, case)
        assert set(got) == set(expected[name]), name
        for k, v in expected[name].items():
            assert got[k] == pytest.approx(v, rel=1e-15, abs=1e-15), (name, k)
        assert m.oracle(g, rows, m.PARAMETERS)["status"] == "PASS", name
    # isolates produce no pair rows (zero pairs implicit)
    _, rows, _ = values(method_id, STAR)
    assert all("I" not in (r["node_a"], r["node_b"]) for r in rows)


def run_random_oracle(method_id, count=60):
    m = plugin(method_id)
    rng = random.Random(20261208)
    checked = 0
    for _ in range(count):
        patents, n = random_patents(rng)
        g = cooc_graph(patents, n)
        assert m.domain_check(g) == []
        full = m.graph_level(g, m.PARAMETERS)
        idx = list(range(g["node_count"]))
        chunks = [r for k in range(0, len(idx), 3) for r in m.compute_chunk(g, idx[k:k + 3], m.PARAMETERS)]
        assert serialize(chunks) == serialize(full)
        res = m.oracle(g, full, m.PARAMETERS)
        assert res["status"] == "PASS", res
        checked += 1
    assert checked >= 50


def run_negative_and_determinism(method_id):
    m = plugin(method_id)
    # binary graph without frozen counts must be BLOCKED, never coerced to counts
    g = make_graph(["a", "b"], [("a", "b")])
    fails = m.domain_check(g)
    assert fails and fails[0].startswith("DOMAIN_INPUT_NOT_AVAILABLE:")
    # inconsistent counts rejected
    bad = cooc_graph(*PATH)
    bad = {**bad, "cooccurrence_inputs": {**bad["cooccurrence_inputs"], "membership": (1, 0, 1)}}
    assert "DOMAIN_INPUT_PAIR_COUNT_OUT_OF_BOUNDS" in m.domain_check(bad)
    # oracle detects a corrupted value
    g2 = cooc_graph(*TRIANGLE)
    rows = m.graph_level(g2, m.PARAMETERS)
    corrupted = [{**rows[0], "value": rows[0]["value"] + 0.25}] + rows[1:]
    assert m.oracle(g2, corrupted, m.PARAMETERS)["status"] == "FAIL"
    # zero marginal -> None + reason (native NaN never leaks)
    import _bridge_cooc_common as C
    z = cooc_graph(*PATH)
    z = {**z, "cooccurrence_inputs": {**z["cooccurrence_inputs"], "membership": (0, 2, 1),
                                       "pair_count": {(0, 1): 0, (1, 2): 1}}}
    zr = C.pair_rows(z, [0], m._NATIVE_KEY, m._WITH_EXPECTED)
    assert zr[0]["value"] is None and zr[0]["undefined_reason"] == "ZERO_MARGINAL"
    # determinism
    g3 = cooc_graph(*STAR)
    assert serialize(m.graph_level(g3, {})) == serialize(m.graph_level(cooc_graph(*STAR), {}))
    assert m.METHOD_ID == method_id and math.isfinite(m.estimate_work(g3)["est_seconds"])
