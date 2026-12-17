"""P4 lane pathfam: walk_discounted_quality (BCON26 App. B, PDF pp. 26-27; R1-Q3: beta = 0.5 / rho(A_full)).

Parity stated in advance: relative error <= 1e-9 against (i) the native walk_discounted_open_gap_quality (per-ego LU)
and (ii) an independent dense evaluation of the series definition sum_m beta^(m-2) A^m on the ego-deleted matrix.
"""
from __future__ import annotations

import math
import random

import numpy as np
import pytest

import _p4_pathfam_testutil as U

M = U.mod("walk_discounted_quality")
K = U.mod("_p4_pathfam_common")
PP = U.mod("_p4_pathfam_paths")
NATIVE = K.load_native("walk_discounted_quality")
TOL = 1e-9


def _series(adj: dict, i: int, beta: float) -> float:
    A = U.dense(adj)
    keep = [v for v in range(len(adj)) if v != i]
    Am = A[np.ix_(keep, keep)]
    pos = {v: t for t, v in enumerate(keep)}
    total, term = np.zeros_like(Am), Am @ Am
    for _ in range(400):
        total += term
        term = beta * (Am @ term)
        if np.abs(term).max(initial=0.0) < 1e-18:
            break
    alters = sorted(adj[i])
    return sum(1.0 / (1.0 + total[pos[a], pos[b]]) for x, a in enumerate(alters) for b in alters[x + 1:]
               if b not in adj[a])


def _check(adj: dict) -> None:
    graph = U.one_mode_graph(adj)
    rows = U.rows_all(M, graph)
    rho = max(np.linalg.eigvalsh(U.dense(adj))) if len(adj) else 0.0
    beta = None if rho < 1e-12 else 0.5 / rho
    for i, row in enumerate(rows):
        P = sum(1 for x, a in enumerate(sorted(adj[i])) for b in sorted(adj[i])[x + 1:] if b not in adj[a])
        assert row["P"] == P
        if P == 0:
            assert row["PQ_walk"] == 0.0 and row["Q_walk"] is None and row["undefined_reason"] == "P_ZERO_NO_BROKERED_PAIRS"
            continue
        assert row["beta"] == pytest.approx(beta, rel=1e-12)
        assert row["beta_rho_minus_ego_upper_bound"] < 1.0
        ref = NATIVE.walk_discounted_open_gap_quality(U.dense(adj), i, row["beta"])
        assert ref["open_gap_count"] == P
        assert abs(row["PQ_walk"] - ref["walk_discounted_quality"]) <= TOL * max(1.0, ref["walk_discounted_quality"])
        assert abs(row["PQ_walk"] - _series(adj, i, row["beta"])) <= TOL * max(1.0, row["PQ_walk"])
        assert row["Q_walk"] == pytest.approx(row["PQ_walk"] / P, rel=1e-15)


@pytest.mark.parametrize("n", [1, 2, 3, 4, 5])
def test_exhaustive_small_graphs_native_and_series(n):
    for adj in U.all_graphs(n):
        _check(adj)


def test_random_graphs_native_and_series():
    rng = random.Random(20261209)
    for _ in range(40):
        _check(U.random_adj(rng.randint(6, 16), rng.choice([0.15, 0.3, 0.5]), rng))


def test_native_example_path_resolvent_closed_form():
    # native test: C4 through ego 0; ego-deleted graph = path 1-3-2: r_12 = 1/(1 - 2 beta^2)
    adj = U.from_edges(4, [(0, 1), (0, 2), (1, 3), (3, 2)])
    graph = U.one_mode_graph(adj)
    row = U.rows_all(M, graph)[0]
    beta = 0.5 / 2.0            # rho(C4) = 2
    assert row["beta"] == pytest.approx(beta, rel=1e-14)
    assert row["PQ_walk"] == pytest.approx(1.0 / (1.0 + 1.0 / (1.0 - 2.0 * beta ** 2)), rel=1e-13)


def test_star_has_unit_quality_and_zero_spectral_radius_after_ego_deletion():
    adj = U.from_edges(5, [(0, v) for v in range(1, 5)])
    row = U.rows_all(M, U.one_mode_graph(adj))[0]
    assert row["P"] == 6 and row["PQ_walk"] == 6.0 and row["Q_walk"] == 1.0


def test_no_edge_window_has_no_beta_and_no_division():
    graph = U.one_mode_graph({v: set() for v in range(5)})
    for row in U.rows_all(M, graph):
        assert row["beta"] is None and row["rho_full"] == 0.0 and row["P"] == 0 and row["Q_walk"] is None
        assert row["beta_rho_minus_ego_upper_bound"] is None


def test_disconnected_components_and_beta_from_whole_window():
    # two components: K4 (rho 3) and a star K1,3 (rho sqrt 3): beta = 0.5 / 3 for both
    adj = U.from_edges(8, [(a, b) for a in range(4) for b in range(a + 1, 4)] + [(4, 5), (4, 6), (4, 7)])
    rows = U.rows_all(M, U.one_mode_graph(adj))
    assert all(r["beta"] == pytest.approx(0.5 / 3.0, rel=1e-13) for r in rows)
    assert rows[4]["PQ_walk"] == 3.0
    assert rows[4]["beta_rho_minus_ego_upper_bound"] == pytest.approx(0.5 / 3.0 * math.sqrt(3.0), rel=1e-12)
    _check(adj)


def test_sparse_component_path_matches_dense_path(monkeypatch):
    rng = random.Random(3)
    adj = U.random_adj(40, 0.12, rng)
    dense_rows = U.rows_all(M, U.one_mode_graph(adj))
    monkeypatch.setattr(PP, "DENSE_COMPONENT_MAX", 2)
    sparse_rows = U.rows_all(M, U.one_mode_graph(adj))
    for a, b in zip(dense_rows, sparse_rows):
        assert a["P"] == b["P"]
        if a["P"]:
            assert b["PQ_walk"] == pytest.approx(a["PQ_walk"], rel=1e-11)


def test_harness_interface():
    import shb_plugin as plug

    module = U.load_via_harness("walk_discounted_quality")
    assert plug.declared_layers(module) == [*K.LAYERS, "citation_undirected__R1_sym_binary_or"]  # V3.4 R12-B2
    graph = U.one_mode_graph(U.random_adj(12, 0.4, random.Random(1)))
    est = plug.validated_estimate(module, graph)
    assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 0
    with pytest.raises(ValueError, match="PARAMETER_MISMATCH"):
        module.compute_chunk(graph, [0], {**module.PARAMETERS, "beta_c": 0.9})


def test_oracle_passes_on_synthetic_sidecar_and_detects_corruption(tmp_path):
    adj = U.random_adj(30, 0.15, random.Random(11))
    graph = U.sidecar_one_mode(tmp_path / "net", adj)
    rows = U.rows_all(M, graph)
    out = M.oracle(graph, rows, M.PARAMETERS)
    assert out["status"] == "PASS" and out["details"]["native_checked"] > 0
    i = next(t for t, r in enumerate(rows) if r["P"] > 0)
    bad = [dict(r) for r in rows]
    bad[i]["PQ_walk"] *= 1.0 + 1e-6
    assert M.oracle(graph, bad, M.PARAMETERS)["status"] == "FAIL"


def test_oracle_reference_paths_agree_with_native():
    rng = random.Random(21)
    for _ in range(10):
        adj = U.random_adj(rng.randint(8, 20), 0.3, rng)
        graph = U.one_mode_graph(adj)
        rows = U.rows_all(M, graph)
        for i, row in enumerate(rows):
            if not row["P"]:
                continue
            nat = M.native_reference(graph, i, row["beta"])
            assert M.dense_reference(graph, i, row["beta"]) == pytest.approx(nat, rel=TOL)
            assert M.series_reference(graph, i, row["beta"]) == pytest.approx(nat, rel=TOL)


def test_oracle_fails_when_budget_leaves_too_few_checked_units(tmp_path, monkeypatch):
    adj = U.random_adj(30, 0.2, random.Random(12))
    graph = U.sidecar_one_mode(tmp_path / "net", adj)
    rows = U.rows_all(M, graph)
    monkeypatch.setattr(M, "NATIVE_ORACLE_SECONDS", 1e-9)
    monkeypatch.setattr(M, "DENSE_ORACLE_SECONDS", 0.0)
    monkeypatch.setattr(M, "SERIES_ORACLE_SECONDS", 0.0)
    out = M.oracle(graph, rows, M.PARAMETERS)
    assert out["status"] == "FAIL" and out["checked_units"] < out["details"]["required_checked_units"]
