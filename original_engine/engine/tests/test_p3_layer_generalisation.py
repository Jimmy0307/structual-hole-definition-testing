"""P3: the 17 CALLABLE plugins on synthetic one-mode undirected sidecar layers (receipt-bound NODES/EDGES parquet)."""
from __future__ import annotations

import json
import random

import pytest

import _sidecar_p3_support as T
from _burt_test_support import make_graph

CALLABLE_17 = [
    "Jaccard", "O_over_E_independence", "articulation", "association_strength", "bridges", "constraint_count",
    "constraint_fractional", "constraint_maximum_conjecture_binary", "constraint_minimum_binary", "cosine",
    "dyadic_component", "inclusion_index", "inverse_degree_effect", "normalized_constraint_binary", "redundancy",
    "three_term_decomposition", "triadic_quadratic_components",
]
NEW_UNDIRECTED = ["constraint_binary", "efficiency", "local_constraint"]
PROJECTIONS = ["CPC_subclass_projection", "CPC_group_projection", "inventor_projection"]
BINARY_TOPOLOGY = ["constraint_maximum_conjecture_binary", "constraint_minimum_binary", "dyadic_component",
                   "inverse_degree_effect", "normalized_constraint_binary", "redundancy", "three_term_decomposition",
                   "triadic_quadratic_components", "articulation", "bridges"]


def _graph(tmp_path, layer="CPC_subclass_projection", seed=11, n=24, p=0.25, **kw):
    rng = random.Random(seed)
    edges = T.random_edges(n - 2, p, rng)  # the last two nodes are isolates
    return T.write_undirected(tmp_path / f"{layer}_{seed}", n, edges, layer=layer, seed=seed, **kw), edges


@pytest.mark.parametrize("name", CALLABLE_17 + NEW_UNDIRECTED)
def test_domain_declares_layers_and_graph_type(name):
    plugin = T.load_plugin(name)
    assert plugin.DOMAIN["graph_type"] == "one_mode_undirected"
    layers = plugin.DOMAIN["network_layers"]
    assert set(PROJECTIONS) <= set(layers)
    assert ("assignee_projection" in layers) == (name in CALLABLE_17)
    json.dumps(plugin.DOMAIN)


@pytest.mark.parametrize("name", [m for m in CALLABLE_17 if m != "constraint_fractional"] + NEW_UNDIRECTED)
@pytest.mark.parametrize("layer", PROJECTIONS)
def test_sidecar_run_oracle_and_estimate(tmp_path, name, layer):
    plugin = T.load_plugin(name)
    graph, _ = _graph(tmp_path, layer=layer)
    graph = T.prepared(plugin, graph)
    assert plugin.domain_check(graph) == []
    rows = T.run_plugin(plugin, graph)
    assert rows and all(set(r) == set(plugin.OUTPUT_COLUMNS) for r in rows) or plugin.METHOD_ID == "bridges"
    result = plugin.oracle(graph, rows, plugin.PARAMETERS)
    assert result["status"] == "PASS", result
    assert result["checked_units"] > 0
    estimate = plugin.estimate_work(graph)
    for key in ("work_units", "est_seconds", "est_peak_rss_bytes", "est_output_bytes"):
        assert isinstance(estimate[key], (int, float)) and estimate[key] >= 0
    json.dumps(estimate, allow_nan=False)


@pytest.mark.parametrize("name", BINARY_TOPOLOGY)
def test_sidecar_rows_equal_assignee_path_on_same_topology(tmp_path, name):
    """Compute is layer-independent: the same topology gives the same rows through the P0-shape graph."""
    plugin = T.load_plugin(name)
    sidecar, edges = _graph(tmp_path, seed=5)
    p0 = make_graph(sidecar["node_count"], edges)
    assert T.serialize(T.run_plugin(plugin, T.prepared(plugin, sidecar))) == T.serialize(T.run_plugin(plugin, p0))


def test_fractional_requires_frozen_rule(tmp_path):
    plugin = T.load_plugin("constraint_fractional")
    for layer in PROJECTIONS:
        graph, _ = _graph(tmp_path, layer=layer)
        graph = T.prepared(plugin, graph)
        assert plugin.domain_check(graph) == [f"DOMAIN_INPUT_NOT_AVAILABLE:fractional_rule_not_frozen:{layer}"]


def test_fractional_runs_when_rule_frozen(tmp_path):
    plugin = T.load_plugin("constraint_fractional")
    rng = random.Random(3)
    edges = T.random_edges(20, 0.3, rng)
    counts = [rng.randint(1, 4) for _ in edges]
    fractional = [c * rng.choice((0.5, 1.0, 1 / 3)) for c in counts]
    graph = T.write_undirected(tmp_path / "frac", 22, edges, counts=counts, fractional=fractional,
                               fractional_rule="sum over shared patents of 1/(team_size-1)")
    graph = T.prepared(plugin, graph)
    assert plugin.domain_check(graph) == []
    rows = T.run_plugin(plugin, graph)
    weights = graph["domain_inputs"]["fractional_tie_weights"]["weights"]
    assert sorted(w for ws in weights for w in ws) == sorted(fractional * 2)
    assert plugin.oracle(graph, rows, plugin.PARAMETERS)["status"] == "PASS"


def test_count_weights_come_from_shared_patent_count(tmp_path):
    plugin = T.load_plugin("constraint_count")
    edges = [(0, 1), (0, 2), (1, 2), (2, 3)]
    graph = T.write_undirected(tmp_path / "cnt", 5, edges, counts=[3, 1, 2, 7])
    graph = T.prepared(plugin, graph)
    payload = graph["domain_inputs"]["tie_counts"]
    assert payload["weights"][2] == (1.0, 2.0, 7.0) and payload["strength"][2] == 10.0
    assert all(payload["checks"].values())


def test_cooc_inputs_use_membership_and_population(tmp_path):
    plugin = T.load_plugin("cosine")
    edges = [(0, 1), (1, 2)]
    graph = T.write_undirected(tmp_path / "co", 4, edges, counts=[2, 1], membership=[3, 5, 2, 1])
    graph = T.prepared(plugin, graph)
    rows = T.run_plugin(plugin, graph)
    assert rows[0]["population_n"] == T.POPULATION_2016
    assert rows[0]["value"] == pytest.approx(2 / (3 * 5) ** 0.5, abs=1e-15)
    assert [(r["node_a"], r["node_b"]) for r in rows] == [("n000", "n001"), ("n001", "n002")]


@pytest.mark.parametrize("name", ["redundancy", "cosine", "constraint_count", "articulation", "efficiency"])
def test_layer_not_declared_is_reported(tmp_path, name):
    plugin = T.load_plugin(name)
    graph, _ = _graph(tmp_path, layer="CPC_patent_incidence")
    failures = plugin.domain_check(graph)
    assert "DOMAIN_LAYER_NOT_APPLICABLE:CPC_patent_incidence" in failures


@pytest.mark.parametrize("name", ["redundancy", "three_term_decomposition", "Jaccard", "bridges", "constraint_binary"])
def test_receipt_tamper_detected(tmp_path, name):
    plugin = T.load_plugin(name)
    graph, _ = _graph(tmp_path)
    receipt = tmp_path / "CPC_subclass_projection_11" / "NETWORK_RECEIPT.json"
    receipt.write_text(receipt.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert "DOMAIN_INPUT_SHA256_MISMATCH:NETWORK_RECEIPT.json" in plugin.domain_check(graph)


@pytest.mark.parametrize("name", ["constraint_count", "cosine"])
def test_edges_tamper_detected(tmp_path, name):
    plugin = T.load_plugin(name)
    graph, _ = _graph(tmp_path)
    edges = tmp_path / "CPC_subclass_projection_11" / "EDGES.parquet"
    edges.write_bytes(edges.read_bytes() + b"\0")
    with pytest.raises(ValueError, match="DOMAIN_INPUT_SHA256_MISMATCH:EDGES.parquet"):
        plugin.attach_domain_inputs(graph, T.WINDOW)


def test_graph_type_mismatch_reported(tmp_path):
    plugin = T.load_plugin("redundancy")
    graph, _ = _graph(tmp_path)
    assert "GRAPH_TYPE_NOT_IN_DOMAIN:one_mode_directed" in plugin.domain_check({**graph, "graph_type": "one_mode_directed"})


def test_oracle_detects_corrupted_sidecar_row(tmp_path):
    plugin = T.load_plugin("three_term_decomposition")
    graph, _ = _graph(tmp_path)
    rows = T.run_plugin(plugin, graph)
    bad = [dict(r) for r in rows]
    target = next(r for r in bad if r["overall_constraint"] is not None)
    target["overall_constraint"] += 1e-9
    assert plugin.oracle(graph, bad, plugin.PARAMETERS)["status"] == "FAIL"


def test_oracle_skips_core_parity_on_sidecar(tmp_path):
    plugin = T.load_plugin("normalized_constraint_binary")
    graph, _ = _graph(tmp_path)
    result = plugin.oracle(graph, T.run_plugin(plugin, graph), plugin.PARAMETERS)
    assert result["details"]["core_constraint_parity"] == "SKIPPED_CORE_CONSTRAINT_NONE"


def test_estimate_on_cpc_subgroup_scale_degree_vector():
    """Degree-only graph (no adjacency) of CPC-subgroup-like scale: estimates stay finite and large."""
    rng = random.Random(1)
    degree = [rng.choice((0, 3, 20, 60, 400, 2000)) for _ in range(5000)]
    m = sum(degree) // 2
    graph = {"node_ids": tuple(f"c{i}" for i in range(5000)), "degree": tuple(degree), "node_count": 5000,
             "edge_count": m, "network_layer": "CPC_group_projection", "isolate_count": degree.count(0)}
    for name in ("constraint_binary", "dyadic_component", "cosine", "articulation"):
        est = T.load_plugin(name).estimate_work(graph)
        assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 3e8 and est["est_output_bytes"] > 0
