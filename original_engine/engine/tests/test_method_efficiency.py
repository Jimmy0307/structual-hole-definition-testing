"""P3 plugin efficiency: hand toys, native parity on 60 seeded random sidecar graphs, determinism, isolates."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

import _sidecar_p3_support as T

P = T.load_plugin("efficiency")
NATIVE = P.C.load_native("native_burt_constraint_methods")


def _sidecar(tmp_path, n, edges, tag="g"):
    return T.write_undirected(tmp_path / tag, n, edges)


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


def test_hand_toys(tmp_path):
    star = _by_id(T.run_plugin(P, _sidecar(tmp_path, 4, [(0, 1), (0, 2), (0, 3)], "star")))
    assert star["n000"]["efficiency"] == 1.0 and star["n000"]["ties_among_alters"] == 0
    tri = _by_id(T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1), (0, 2), (1, 2)], "tri")))
    assert tri["n000"]["efficiency"] == pytest.approx(0.5, abs=1e-15)          # (2 - 2*1/2) / 2
    k4 = _by_id(T.run_plugin(P, _sidecar(tmp_path, 4, [(a, b) for a in range(4) for b in range(a + 1, 4)], "k4")))
    assert k4["n000"]["efficiency"] == pytest.approx(1 / 3, abs=1e-15)         # (3 - 2*3/3) / 3


def test_isolates_undefined(tmp_path):
    rows = _by_id(T.run_plugin(P, _sidecar(tmp_path, 4, [(0, 1)])))
    assert rows["n003"]["efficiency"] is None and rows["n003"]["undefined_reason"] == "ISOLATE_UNDEFINED"
    assert math.isnan(NATIVE.efficiency_binary(np.zeros((1, 1)))[0])


def test_native_full_matrix_parity_on_60_random_graphs(tmp_path):
    rng = random.Random(77)
    for k in range(60):
        n = rng.randint(1, 16)
        edges = T.random_edges(n, rng.choice((0.1, 0.3, 0.6, 0.95)), rng)
        graph = _sidecar(tmp_path, n, edges, f"r{k}")
        assert P.domain_check(graph) == []
        rows = T.run_plugin(P, graph)
        A = np.zeros((n, n), dtype=np.int64)
        for a, b in edges:
            A[a, b] = A[b, a] = 1
        native = NATIVE.efficiency_binary(A)
        for i, row in enumerate(rows):
            if math.isnan(native[i]):
                assert row["efficiency"] is None
            else:
                assert row["efficiency"] == pytest.approx(native[i], abs=1e-12)
        assert P.oracle(graph, rows, P.PARAMETERS)["status"] == "PASS"


def test_deterministic_and_oracle_detects_error(tmp_path):
    graph = _sidecar(tmp_path, 12, T.random_edges(12, 0.4, random.Random(2)))
    rows = T.run_plugin(P, graph)
    assert T.serialize(rows) == T.serialize(T.run_plugin(P, graph))
    bad = [dict(r) for r in rows]
    next(r for r in bad if r["efficiency"] is not None)["efficiency"] += 1e-8
    assert P.oracle(graph, bad, P.PARAMETERS)["status"] == "FAIL"


def test_layers_exclude_directed_and_two_mode():
    layers = P.DOMAIN["network_layers"]
    assert "citation_directed" not in layers and "inventor_patent_incidence" not in layers
    assert "assignee_projection" not in layers
