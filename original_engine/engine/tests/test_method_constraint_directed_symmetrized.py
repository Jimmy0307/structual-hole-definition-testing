"""P3 plugin constraint_directed_symmetrized: hand toys, native parity on 60 seeded random directed sidecar graphs,
determinism, isolates, directed-domain guards."""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

import _sidecar_p3_support as T

P = T.load_plugin("constraint_directed_symmetrized")
NATIVE = P.load_native()


def _sidecar(tmp_path, n, arcs, tag="d"):
    return T.prepared(P, T.write_directed(tmp_path / tag, n, arcs))


def _by_id(rows):
    return {r["node_id"]: r for r in rows}


def test_native_is_original_path_and_hash():
    assert P.native_failures() == []
    assert P.NATIVE_PATH.parent == P.C.CLOSURE_DIR


def test_hand_toys(tmp_path):
    recip = _by_id(T.run_plugin(P, _sidecar(tmp_path, 2, [(0, 1), (1, 0)], "recip")))
    assert recip["n000"]["constraint"] == 1.0 and recip["n000"]["reciprocal_ties"] == 1
    assert recip["n000"]["strength"] == 2.0
    chain = _by_id(T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1), (1, 2)], "chain")))
    assert chain["n001"]["constraint"] == pytest.approx(0.5, abs=1e-15)
    assert (chain["n001"]["out_degree"], chain["n001"]["in_degree"], chain["n001"]["degree"]) == (1, 1, 2)
    # ego 0 with a reciprocal tie to 1 (weight 2) and a one-way tie to 2 (weight 1): p = 2/3, 1/3; no shared alters
    mixed = _by_id(T.run_plugin(P, _sidecar(tmp_path, 3, [(0, 1), (1, 0), (0, 2)], "mixed")))
    assert mixed["n000"]["constraint"] == pytest.approx((2 / 3) ** 2 + (1 / 3) ** 2, abs=1e-15)


def test_isolates_undefined(tmp_path):
    rows = _by_id(T.run_plugin(P, _sidecar(tmp_path, 4, [(0, 1)])))
    assert rows["n003"]["constraint"] is None and rows["n003"]["undefined_reason"] == "ISOLATE_UNDEFINED"
    assert math.isnan(NATIVE.directed_constraint_symmetrized(np.zeros((1, 1)))["constraint"][0])


def test_native_full_matrix_parity_on_60_random_graphs(tmp_path):
    rng = random.Random(20261209)
    for k in range(60):
        n = rng.randint(1, 14)
        arcs = T.random_arcs(n, rng.choice((0.05, 0.15, 0.35, 0.7)), rng)
        graph = _sidecar(tmp_path, n, arcs, f"r{k}")
        assert P.domain_check(graph) == []
        rows = T.run_plugin(P, graph)
        A = np.zeros((n, n))
        for a, b in arcs:
            A[a, b] = 1.0
        native = NATIVE.directed_constraint_symmetrized(A)["constraint"]
        for i, row in enumerate(rows):
            if math.isnan(native[i]):
                assert row["constraint"] is None
            else:
                assert row["constraint"] == pytest.approx(native[i], abs=1e-12)
        assert P.oracle(graph, rows, P.PARAMETERS)["status"] == "PASS"


def test_direction_reversal_preserves_values(tmp_path):
    rng = random.Random(3)
    arcs = T.random_arcs(10, 0.25, rng)
    forward = T.run_plugin(P, _sidecar(tmp_path, 10, arcs, "f"))
    reverse = T.run_plugin(P, _sidecar(tmp_path, 10, [(b, a) for a, b in arcs], "r"))
    assert [r["constraint"] for r in forward] == [r["constraint"] for r in reverse]


def test_deterministic_and_oracle_detects_error(tmp_path):
    graph = _sidecar(tmp_path, 12, T.random_arcs(12, 0.2, random.Random(6)))
    rows = T.run_plugin(P, graph)
    assert T.serialize(rows) == T.serialize(T.run_plugin(P, graph))
    bad = [dict(r) for r in rows]
    next(r for r in bad if r["constraint"] is not None)["constraint"] += 1e-8
    assert P.oracle(graph, bad, P.PARAMETERS)["status"] == "FAIL"


def test_compute_without_prepare_matches(tmp_path):
    raw = T.write_directed(tmp_path / "raw", 9, T.random_arcs(9, 0.3, random.Random(1)))
    assert T.serialize(T.run_plugin(P, raw)) == T.serialize(T.run_plugin(P, T.prepared(P, raw)))


def test_directed_domain_guards(tmp_path):
    graph = _sidecar(tmp_path, 4, [(0, 1), (1, 2)])
    assert "IN_ADJACENCY_NOT_TRANSPOSE_OF_OUT" in P.domain_check({**graph, "in_adjacency": ((), (), (1,), ())})
    assert "SELF_LOOP_NOT_IN_DOMAIN" in P.domain_check({**graph, "out_adjacency": ((0, 1), (2,), (), ())})
    assert "DOMAIN_LAYER_NOT_APPLICABLE:CPC_subclass_projection" in P.domain_check(
        {**graph, "network_layer": "CPC_subclass_projection"})
    undirected = T.write_undirected(tmp_path / "u", 3, [(0, 1)])
    assert P.domain_check({**undirected, "network_layer": "citation_directed"})
    assert P.DOMAIN["graph_type"] == "one_mode_directed" and P.DOMAIN["network_layers"] == ["citation_directed", "citation_directed__R1_internal_window"]  # V3.4 R12-B2
