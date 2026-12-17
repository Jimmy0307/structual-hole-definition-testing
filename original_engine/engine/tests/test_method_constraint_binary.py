"""P3 plugin constraint_binary: hand toys, native parity on 60 seeded random sidecar graphs, determinism, isolates."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

import _sidecar_p3_support as T

P = T.load_plugin("constraint_binary")
NATIVE = P.C.load_native("native_burt_constraint_methods")


def _sidecar(tmp_path, n, edges, tag="g"):
    return T.write_undirected(tmp_path / tag, n, edges)


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


def test_hand_toys(tmp_path):
    star = _by_id(T.run_plugin(P, _sidecar(tmp_path, 4, [(0, 1), (0, 2), (0, 3)], "star")))
    assert star["n000"]["constraint"] == pytest.approx(1 / 3, abs=1e-15)   # 3 * (1/3)^2
    assert star["n001"]["constraint"] == pytest.approx(1.0, abs=1e-15)     # single alter
    tri = _by_id(T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1), (0, 2), (1, 2)], "tri")))
    assert tri["n000"]["constraint"] == pytest.approx(2 * (0.5 + 0.25) ** 2, abs=1e-15)  # 1.125
    path = _by_id(T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1), (1, 2)], "path")))
    assert path["n001"]["constraint"] == pytest.approx(0.5, abs=1e-15)


def test_isolates_undefined(tmp_path):
    rows = _by_id(T.run_plugin(P, _sidecar(tmp_path, 5, [(0, 1)])))
    for node in ("n002", "n003", "n004"):
        assert rows[node]["constraint"] is None and rows[node]["undefined_reason"] == "ISOLATE_UNDEFINED"
    assert math.isnan(NATIVE.constraint_binary(np.zeros((1, 1)))[0])


def test_native_full_matrix_parity_on_60_random_graphs(tmp_path):
    rng = random.Random(20261208)
    for k in range(60):
        n = rng.randint(1, 16)
        edges = T.random_edges(n, rng.choice((0.1, 0.3, 0.6, 0.95)), rng)
        graph = _sidecar(tmp_path, n, edges, f"r{k}")
        assert P.domain_check(graph) == []
        rows = T.run_plugin(P, graph)
        A = np.zeros((n, n))
        for a, b in edges:
            A[a, b] = A[b, a] = 1.0
        native = NATIVE.constraint_binary(A)
        for i, row in enumerate(rows):
            if math.isnan(native[i]):
                assert row["constraint"] is None
            else:
                assert row["constraint"] == pytest.approx(native[i], abs=1e-12)
        assert P.oracle(graph, rows, P.PARAMETERS)["status"] == "PASS"


def test_binary_stub_reduction_is_exact(tmp_path):
    rng = random.Random(4)
    edges = T.random_edges(14, 0.35, rng)
    graph = _sidecar(tmp_path, 14, edges)
    A = np.zeros((14, 14))
    for a, b in edges:
        A[a, b] = A[b, a] = 1.0
    full = NATIVE.constraint_binary(A)
    L = P.L
    for i in range(14):
        if graph["degree"][i]:
            local = NATIVE.constraint_binary(L.native_binary_stub_matrix(graph["adjacency"], graph["degree"], i)[0])
            assert local[0] == pytest.approx(full[i], abs=1e-13)


def test_deterministic_and_oracle_detects_error(tmp_path):
    graph = _sidecar(tmp_path, 12, T.random_edges(12, 0.4, random.Random(9)))
    rows = T.run_plugin(P, graph)
    assert T.serialize(rows) == T.serialize(T.run_plugin(P, graph))
    bad = [dict(r) for r in rows]
    next(r for r in bad if r["constraint"] is not None)["constraint"] += 1e-8
    assert P.oracle(graph, bad, P.PARAMETERS)["status"] == "FAIL"


def test_assignee_not_declared_and_parameters_frozen(tmp_path):
    assert "assignee_projection" not in P.DOMAIN["network_layers"]
    assert P.domain_check({**_sidecar(tmp_path, 3, [(0, 1)]), "network_layer": "assignee_projection"})
    with pytest.raises(ValueError):
        P.compute_chunk(_sidecar(tmp_path, 3, [(0, 1)], "h"), [0], {"formula_version": "other"})
