"""Shared fixtures for the P4 lane descbetw tests (not a test module).  Builds on the C1b fixtures
(_p4_c1b_testutil: harness-shaped graph dicts, receipt-backed synthetic sidecars, real windows through the harness
NetworkIndex) and adds count-weighted sidecars and the real P0 assignee windows (read-only)."""
from __future__ import annotations

import random
from pathlib import Path

import _p4_c1b_testutil as U  # noqa: F401  (also puts methods/ and harness/ on sys.path)

S = U.S
ALL_LAYERS = ("assignee_projection", "CPC_subclass_projection", "CPC_group_projection", "inventor_projection",
              "CPC_patent_incidence", "assignee_patent_incidence", "inventor_patent_incidence", "citation_directed")


def check_interface(method: str, declared: tuple[str, ...], graph_type: str = "one_mode_undirected",
                    unit_level: str = "node") -> object:
    """Frozen-interface validation through the REAL harness loader + layer domain gate + estimate validation."""
    import shb_plugin as plug

    module = plug.load_plugin(S / "methods" / f"{method}.py", S / "methods")
    assert module.METHOD_ID == method
    assert plug.declared_layers(module) == list(declared)
    assert plug.declared_graph_type(module) == graph_type
    assert plug.unit_level(module) == unit_level
    for layer in ALL_LAYERS:
        blocked = plug.layer_domain_block(module, layer, graph_type)
        assert (blocked is None) == (layer in declared), (layer, blocked)
    for path, sha in module.SOURCE["native_code_sha256"].items():
        assert U._sha(Path(path)) == sha
    est = plug.validated_estimate(module, U.one_mode_graph(U.random_adj(12, 0.4, random.Random(5))))
    assert est["est_seconds"] > 0 and est["est_peak_rss_bytes"] > 0
    return module


def sidecar_counts(folder: Path, adj: dict, counts: dict, layer: str = "CPC_subclass_projection",
                   strength_override: dict | None = None) -> dict:
    """Synthetic receipt-backed sidecar with arbitrary shared_patent_count per edge (counts[(a,b)], a<b)."""
    import shb_graph_sidecar as sidecar

    folder.mkdir(parents=True, exist_ok=True)
    n = len(adj)
    ids = [f"n{i:03d}" for i in range(n)]
    pairs = sorted((a, b) for a in range(n) for b in adj[a] if a < b)
    degree = [len(adj[i]) for i in range(n)]
    strength = [sum(counts[(min(i, j), max(i, j))] for j in adj[i]) for i in range(n)]
    for i, v in (strength_override or {}).items():
        strength[i] = v
    U._write(folder / "NODES.parquet", {"node_index": list(range(n)), "node_id": ids, "membership_count": [1] * n,
                                        "degree": degree, "strength_count": strength})
    U._write(folder / "EDGES.parquet", {"u": [a for a, _ in pairs], "v": [b for _, b in pairs],
                                        "shared_patent_count": [counts[p] for p in pairs]})
    outputs = [U._record(folder / "EDGES.parquet", len(pairs)), U._record(folder / "NODES.parquet", n)]
    cnt = {"node_count": n, "edge_count": len(pairs), "isolate_count": degree.count(0),
           "max_degree": max(degree, default=0), "arc_count": None, "incidence_rows": None}
    U._receipt(folder, layer, "one_mode_undirected", outputs, cnt)
    return sidecar.load_sidecar_graph(U._expectation(folder, layer, "one_mode_undirected", outputs, cnt))


def assignee_graph(window: str) -> dict:
    """Real frozen P0 assignee window (NODE_LEVEL_CORE + PROJECTION_EDGES) through the P0 loader, as the harness."""
    import sys

    from _bridge_cooc_window_inputs import WINDOW_INPUTS
    from shb_config import load_config

    cfg = load_config()
    if cfg["p0_src"] not in sys.path:
        sys.path.insert(0, cfg["p0_src"])
    from production_graph import load_assignee_binary_graph

    spec = WINDOW_INPUTS[window]
    graph = load_assignee_binary_graph(spec["files"]["marginals"]["path"], spec["files"]["pair_counts"]["path"],
                                       expected_nodes=spec["expected_node_count"],
                                       expected_edges=spec["expected_edge_count"])
    return {**graph, "network_layer": "assignee_projection", "window_id": window, "graph_type": "one_mode_undirected",
            "network_dir": None, "network_fingerprint_sha256": "test"}
