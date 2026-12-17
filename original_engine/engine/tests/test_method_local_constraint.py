"""P3 plugin local_constraint: hand toys, native parity on 60 seeded random sidecar graphs, determinism, isolates."""
from __future__ import annotations

import random

import numpy as np
import pytest

import _sidecar_p3_support as T

P = T.load_plugin("local_constraint")
NATIVE = P.C.load_native("native_burt_constraint_methods")


def _sidecar(tmp_path, n, edges, tag="g"):
    return T.write_undirected(tmp_path / tag, n, edges)


def test_hand_toys(tmp_path):
    rows = T.run_plugin(P, _sidecar(tmp_path, 4, [(0, 1), (0, 2), (0, 3)], "star"))
    center = [r for r in rows if r["ego_id"] == "n000"]
    assert [r["alter_id"] for r in center] == ["n001", "n002", "n003"]
    assert all(r["c_ij"] == pytest.approx(1 / 9, abs=1e-15) for r in center)
    tri = T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1), (0, 2), (1, 2)], "tri"))
    assert all(r["c_ij"] == pytest.approx(0.5625, abs=1e-15) and r["indirect_share"] == 0.25 for r in tri)


def test_isolate_placeholder(tmp_path):
    rows = T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1)]))
    iso = [r for r in rows if r["ego_id"] == "n002"]
    assert iso == [{"unit_id": "n002|", "ego_id": "n002", "alter_id": None, "ego_degree": 0, "p_ij": None,
                    "indirect_share": None, "c_ij": None, "undefined_reason": "ISOLATE_UNDEFINED_NO_ALTERS"}]


def test_native_full_matrix_parity_on_60_random_graphs(tmp_path):
    rng = random.Random(31)
    for k in range(60):
        n = rng.randint(1, 15)
        edges = T.random_edges(n, rng.choice((0.1, 0.3, 0.6, 0.95)), rng)
        graph = _sidecar(tmp_path, n, edges, f"r{k}")
        assert P.domain_check(graph) == []
        rows = T.run_plugin(P, graph)
        A = np.zeros((n, n))
        for a, b in edges:
            A[a, b] = A[b, a] = 1.0
        native = NATIVE.local_constraint(A)
        pos = {f"n{i:03d}": i for i in range(n)}
        for row in rows:
            if row["alter_id"] is not None:
                assert row["c_ij"] == pytest.approx(native[pos[row["ego_id"]], pos[row["alter_id"]]], abs=1e-12)
        assert len([r for r in rows if r["alter_id"] is not None]) == 2 * len(edges)
        assert P.oracle(graph, rows, P.PARAMETERS)["status"] == "PASS"


def test_matches_dyadic_component_and_p0_schema(tmp_path):
    graph = _sidecar(tmp_path, 14, T.random_edges(14, 0.3, random.Random(8)))
    dyadic = T.load_plugin("dyadic_component")
    assert T.serialize(T.run_plugin(P, graph)) == T.serialize(T.run_plugin(dyadic, graph))
    assert {"ego_id", "alter_id", "p_ij", "indirect_share", "c_ij"} <= set(P.OUTPUT_COLUMNS)


def test_deterministic_and_oracle_detects_error(tmp_path):
    graph = _sidecar(tmp_path, 12, T.random_edges(12, 0.4, random.Random(5)))
    rows = T.run_plugin(P, graph)
    assert T.serialize(rows) == T.serialize(T.run_plugin(P, graph))
    bad = [dict(r) for r in rows]
    next(r for r in bad if r["c_ij"] is not None)["c_ij"] += 1e-8
    assert P.oracle(graph, bad, P.PARAMETERS)["status"] == "FAIL"
    assert "assignee_projection" not in P.DOMAIN["network_layers"]
