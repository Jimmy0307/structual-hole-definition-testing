"""P4 lane pathfam: GH20 SHCE engine (R1-Q1).  No plugin file exists yet (registry-ID mapping is an open question);
the engine and the parameter-set cell functions are tested directly.

Parity stated in advance: absolute/relative error <= 1e-9 against the native shce_geodesic.shce_geodesic_payoff
(explicit enumeration of every geodesic) and the native dmax = 2 exact reduction of shce_two_step.py
(S b = delta * dist2_count, H b = 2 delta * PQ with PQ from metrics_v2.score).
"""
from __future__ import annotations

import random

import numpy as np
import pytest

import _p4_pathfam_testutil as U

K = U.mod("_p4_pathfam_common")
SH = U.mod("_p4_pathfam_shce")
SC = U.mod("_p4_pathfam_shce_cell")
NATIVE = K.load_native("shce_geodesic")
TOL = 1e-9


def _check_native(adj: dict, sets: list[dict]) -> None:
    graph = U.one_mode_graph(adj)
    if graph["edge_count"] == 0:
        with pytest.raises(ValueError, match="SHCE_EMPTY_GRAPH_COST_NORMALISER_UNDEFINED"):
            SH.shce_vectors(graph, 0.9, 10)
        return
    n = len(adj)
    for p in sets:
        rows = SC.compute_chunk(graph, list(range(n)), p, p)
        ref = NATIVE.shce_geodesic_payoff(U.dense(adj), np.ones(n), p["delta"], p["dmax"], p["gamma"], p["eta"])
        for i, row in enumerate(rows):
            assert abs(row["SHCE"] - ref["scores"][i]) <= TOL * max(1.0, abs(ref["scores"][i]))
            assert abs(row["Sb"] - ref["S"][i].sum()) <= TOL * max(1.0, ref["S"][i].sum())
            assert abs(row["Hb"] - ref["H"][i].sum()) <= TOL * max(1.0, ref["H"][i].sum())
            assert row["cost_factor"] == pytest.approx(ref["cost_factor"], rel=1e-12)


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_exhaustive_small_graphs_primary_sets_match_native(n):
    for adj in U.all_graphs(n):
        _check_native(adj, SH.primary_sets())


def test_random_graphs_primary_and_dmax2_grid_match_native():
    rng = random.Random(20261209)
    grid = SH.dmax2_sensitivity_sets()
    for _ in range(25):
        adj = U.random_adj(rng.randint(6, 14), rng.choice([0.15, 0.3, 0.5]), rng)
        _check_native(adj, SH.primary_sets() + rng.sample(grid, 6))


def test_dmax2_matches_native_two_step_reduction():
    metrics = K.load_native("shce_two_step")  # import check (native file hash-bound)
    assert hasattr(metrics, "independent_geodesic")
    rng = random.Random(5)
    for _ in range(20):
        adj = U.random_adj(rng.randint(5, 14), 0.3, rng)
        graph = U.one_mode_graph(adj)
        if graph["edge_count"] == 0:
            continue
        for delta in (0.25, 0.5, 0.75):
            v = SH.shce_vectors(graph, delta, 2)
            for i in range(len(adj)):
                d2 = len(set().union(*(adj[j] for j in adj[i])) - adj[i] - {i}) if adj[i] else 0
                pq = sum(1.0 / len(adj[a] & adj[b]) for x, a in enumerate(sorted(adj[i]))
                         for b in sorted(adj[i])[x + 1:] if b not in adj[a])
                assert v["Sb"][i] == pytest.approx(delta * d2, abs=1e-12)
                assert v["Hb"][i] == pytest.approx(2 * delta * pq, abs=1e-12)


def test_native_dmax3_path_example():
    graph = U.one_mode_graph(U.from_edges(4, [(0, 1), (1, 2), (2, 3)]))
    rows = SC.compute_chunk(graph, [0, 1, 2, 3], SH.parameter_set(0.5, 3, 0.5, 0.0, "t"), SH.parameter_set(0.5, 3, 0.5, 0.0, "t"))
    assert [r["SHCE"] for r in rows] == pytest.approx([1.375, 2.875, 2.875, 1.375], abs=1e-12)


def test_gh20_identity_total_source_equals_total_intermediary_value():
    rng = random.Random(9)
    for _ in range(10):
        graph = U.one_mode_graph(U.random_adj(25, 0.12, rng))
        if graph["edge_count"] == 0:
            continue
        v = SH.shce_vectors(graph, 0.9, 10)
        assert v["sum_Sb"] == pytest.approx(v["sum_Hb"], rel=1e-12)


def test_isolates_and_small_components_score_zero_benefit():
    graph = U.one_mode_graph(U.from_edges(6, [(0, 1), (2, 3), (3, 4)]))
    p = SH.parameter_set(0.9, 10, 0.5, 0.5, "t")
    rows = {r["node_id"]: r for r in SC.compute_chunk(graph, list(range(6)), p, p)}
    assert rows["n005"]["SHCE"] == 0.0 and rows["n005"]["Sb"] == 0.0
    assert rows["n000"]["Sb"] == 0.0 and rows["n000"]["Hb"] == 0.0


def test_parameter_sets_have_distinct_hashes_and_roles():
    prim = SH.primary_sets()
    grid = SH.dmax2_sensitivity_sets()
    assert len(prim) == 6 and len(grid) == 45
    hashes = {K.canonical_sha256(p) for p in prim + grid}
    assert len(hashes) == 51
    assert {(p["eta"], p["gamma"]) for p in prim} == {(e, g) for e in (0.0, 0.5) for g in (0.0, 0.5, 1.0)}
    assert all(p["delta"] == 0.9 and p["dmax"] == 10 and p["b"] == "equal" for p in prim)
    assert all(p["role"].startswith("SENSITIVITY") for p in grid)
    with pytest.raises(ValueError, match="PARAMETER_MISMATCH"):
        SC.compute_chunk(U.one_mode_graph(U.from_edges(3, [(0, 1), (1, 2)])), [0], prim[1], prim[0])


def test_cell_oracle_passes_and_detects_corruption(tmp_path):
    adj = U.random_adj(40, 0.08, random.Random(13))
    graph = U.sidecar_one_mode(tmp_path / "net", adj)
    p = SH.primary_sets()[4]
    rows = SC.compute_chunk(graph, list(range(40)), p, p)
    out = SC.oracle(graph, rows, p)
    assert out["status"] == "PASS" and out["details"]["Hb_full_check"] is True
    bad = [dict(r) for r in rows]
    j = max(range(40), key=lambda t: rows[t]["Hb"])
    bad[j]["Hb"] += 1e-3
    assert SC.oracle(graph, bad, p)["status"] == "FAIL"
