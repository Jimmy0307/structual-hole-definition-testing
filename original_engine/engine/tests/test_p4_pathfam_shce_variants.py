"""V3.2 staging (round 5 A1): six GH20 primary SHCE execution IDs, one parameter set each.

Parity stated in advance: relative error <= 1e-9 against the native shce_geodesic.shce_geodesic_payoff per set, and
exact linear-combination parity across the six sets (shared S b, H b; only gamma / eta differ).
Run:  python -B -m pytest <this file> -q -p no:cacheprovider --basetemp=...
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import numpy as np
import pytest

import os

S = next(p for p in Path(__file__).resolve().parents if (p / "harness").is_dir() and (p / "methods").is_dir())
# plugins: S/methods after the V3.2 switch; the staging folder before it (override with PATHFAM_V32_METHODS_DIR)
_STAGE = S / "p4_staging_v3_2" / "pathfam" / "methods"
STAGED = Path(os.environ.get("PATHFAM_V32_METHODS_DIR")
              or (S / "methods" if (S / "methods" / "SHCE_GH20_dmax10_eta0_gamma0.py").is_file() else _STAGE))
for _p in (S / "tests", S / "methods", S / "harness"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
sys.dont_write_bytecode = True

import _p4_pathfam_testutil as U  # noqa: E402
import shb_plugin as plug  # noqa: E402

K = U.mod("_p4_pathfam_common")
SH = U.mod("_p4_pathfam_shce")
NATIVE = K.load_native("shce_geodesic")
TOL = 1e-9
IDS = [f"SHCE_GH20_dmax10_eta{e}_gamma{g}" for e in ("0", "05") for g in ("0", "05", "1")]
REGISTRY_IDS = ("SHCE_longer_distance", "SHCE_dmax2_scenarios", "bonding_utility_scenario", "bridging_utility_scenario",
                "cost_gamma_delta_sensitivity")
MANIFEST = S / "p4_impl" / "pathfam" / "PARAMETER_HASH_MANIFEST.json"


@pytest.fixture(scope="module")
def plugins():
    return {mid: plug.load_plugin(STAGED / f"{mid}.py", S / "methods") for mid in IDS}


def test_six_ids_one_set_each_distinct_hashes_match_manifest(plugins):
    assert sorted(p.stem for p in STAGED.glob("SHCE_*.py")) == sorted(IDS)
    assert not set(IDS) & set(REGISTRY_IDS)
    primary = {(p["eta"], p["gamma"]): p for p in SH.primary_sets()}
    manifest = {s["parameter_sha256"] for s in json.loads(MANIFEST.read_text(encoding="utf-8"))["parameter_sets"]
                if s["role"] == "PRIMARY_GH20_EMPIRICAL_R1Q1"}
    hashes = set()
    for mid, m in plugins.items():
        p = m.PARAMETERS
        assert p == primary[(p["eta"], p["gamma"])]
        assert p["delta"] == 0.9 and p["dmax"] == 10 and p["b"] == "equal"
        assert m.VARIANT["family"] == "SHCE" and m.VARIANT["counted_as_distinct_method"] is False
        assert m.SOURCE["variant"] == m.VARIANT
        hashes.add(plug.parameter_sha256(m) if hasattr(plug, "parameter_sha256") else K.canonical_sha256(p))
    assert len(hashes) == 6 and hashes == {K.canonical_sha256(m.PARAMETERS) for m in plugins.values()}
    assert hashes <= manifest


def test_harness_interface_layers_and_estimate(plugins):
    graph = U.one_mode_graph(U.random_adj(14, 0.3, random.Random(2)))
    for m in plugins.values():
        assert plug.declared_layers(m) == list(K.LAYERS)
        assert plug.declared_graph_type(m) == "one_mode_undirected"
        est = plug.validated_estimate(m, graph)
        assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 0
        for path, sha in m.SOURCE["native_code_sha256"].items():
            assert K.sha256_file(path) == sha


@pytest.mark.parametrize("n", [2, 3, 4, 5])
def test_exhaustive_small_graphs_each_set_matches_native(plugins, n):
    for adj in U.all_graphs(n):
        graph = U.one_mode_graph(adj)
        if graph["edge_count"] == 0:
            continue
        for m in plugins.values():
            p = m.PARAMETERS
            rows = m.compute_chunk(graph, list(range(n)), p)
            ref = NATIVE.shce_geodesic_payoff(U.dense(adj), np.ones(n), p["delta"], p["dmax"], p["gamma"], p["eta"])
            for i, row in enumerate(rows):
                assert abs(row["SHCE"] - ref["scores"][i]) <= TOL * max(1.0, abs(ref["scores"][i]))


def test_random_graphs_each_set_matches_native(plugins):
    rng = random.Random(20261209)
    for _ in range(15):
        adj = U.random_adj(rng.randint(6, 16), rng.choice([0.15, 0.3, 0.5]), rng)
        graph = U.one_mode_graph(adj)
        if graph["edge_count"] == 0:
            continue
        n = len(adj)
        for m in plugins.values():
            p = m.PARAMETERS
            rows = m.compute_chunk(graph, list(range(n)), p)
            ref = NATIVE.shce_geodesic_payoff(U.dense(adj), np.ones(n), p["delta"], p["dmax"], p["gamma"], p["eta"])
            assert max(abs(r["SHCE"] - s) / max(1.0, abs(s)) for r, s in zip(rows, ref["scores"])) <= TOL


def test_cross_set_linear_combination_parity(plugins):
    rng = random.Random(4)
    for _ in range(10):
        graph = U.one_mode_graph(U.random_adj(30, 0.12, rng))
        if graph["edge_count"] == 0:
            continue
        n = graph["node_count"]
        out = {mid: m.compute_chunk(graph, list(range(n)), m.PARAMETERS) for mid, m in plugins.items()}
        base = out[IDS[0]]
        for mid, rows in out.items():
            p = plugins[mid].PARAMETERS
            for r, b in zip(rows, base):
                assert (r["Sb"], r["Hb"], r["cost_factor"], r["degree"]) == (b["Sb"], b["Hb"], b["cost_factor"], b["degree"])
                expected = r["degree"] + p["gamma"] * r["Sb"] + (1 - p["gamma"]) * r["Hb"] - p["eta"] * r["cost_factor"] * r["degree"]
                assert r["SHCE"] == pytest.approx(expected, rel=1e-12, abs=1e-12)


def test_parameter_mismatch_rejected(plugins):
    graph = U.one_mode_graph(U.from_edges(3, [(0, 1), (1, 2)]))
    a, b = plugins[IDS[0]], plugins[IDS[5]]
    with pytest.raises(ValueError, match="PARAMETER_MISMATCH"):
        a.compute_chunk(graph, [0], b.PARAMETERS)


def test_each_oracle_passes_and_detects_corruption(plugins, tmp_path):
    adj = U.random_adj(40, 0.08, random.Random(13))
    graph = U.sidecar_one_mode(tmp_path / "net", adj)
    for mid, m in plugins.items():
        assert m.domain_check(graph) == []
        rows = m.compute_chunk(graph, list(range(40)), m.PARAMETERS)
        out = m.oracle(graph, rows, m.PARAMETERS)
        assert out["status"] == "PASS" and out["details"]["Hb_full_check"] is True, mid
        assert out["details"]["parameter_sha256"] == K.canonical_sha256(m.PARAMETERS)
        bad = [dict(r) for r in rows]
        j = max(range(40), key=lambda t: abs(rows[t]["SHCE"]))
        bad[j]["SHCE"] += 1e-3
        assert m.oracle(graph, bad, m.PARAMETERS)["status"] == "FAIL", mid
