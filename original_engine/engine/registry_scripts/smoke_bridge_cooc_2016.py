"""Smoke run of one articulation/bridges/co-occurrence plugin on the real frozen graph of a window (default 2016).

Runs compute twice (determinism), the oracle, and records wall time and peak working set. Writes nothing except a
JSON line on stdout; the caller aggregates. One method per process so peak RSS is per method.

Usage: python -B registry\\scripts\\smoke_bridge_cooc_2016.py <method_id> [window_id]
"""
from __future__ import annotations

import hashlib
import importlib
import json
import sys
import time
from pathlib import Path

S = Path(__file__).resolve().parents[2]
E = S.parent
sys.path.insert(0, str(S / "methods"))
sys.path.insert(0, str(E / "p0_execution_unlock_20261207" / "src"))

import psutil  # noqa: E402
from production_graph import load_assignee_binary_graph  # noqa: E402

P0_PRODUCTION_GRAPH_SHA256 = "9c7faa7db9fe1c53d0ecb62429b919b2281b9c92ed21e5608d2f613dbf60cd48"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    method_id = sys.argv[1]
    window = sys.argv[2] if len(sys.argv) > 2 else "year_2016"
    if sha(E / "p0_execution_unlock_20261207" / "src" / "production_graph.py") != P0_PRODUCTION_GRAPH_SHA256:
        raise SystemExit("P0 production_graph.py hash mismatch")
    manifest = json.loads((E / "p1_multi_method_expansion_20261207" / "manifests" / f"RSH_{window}.json").read_text())
    ge = manifest["graph_expectation"]
    t0 = time.perf_counter()
    graph = load_assignee_binary_graph(ge["node_file"], ge["edge_file"], expected_nodes=ge["node_count"],
                                       expected_edges=ge["edge_count"])
    load_s = time.perf_counter() - t0
    m = importlib.import_module(method_id)
    t1 = time.perf_counter()
    if hasattr(m, "attach_domain_inputs"):
        graph = m.attach_domain_inputs(graph, window)
    failures = m.domain_check(graph)
    if failures:
        print(json.dumps({"method_id": method_id, "window": window, "domain_failures": failures}))
        return
    attach_s = time.perf_counter() - t1
    t2 = time.perf_counter()
    rows = m.graph_level(graph, m.PARAMETERS)
    if rows is None:
        rows = m.compute_chunk(graph, list(range(graph["node_count"])), m.PARAMETERS)
    compute_s = time.perf_counter() - t2
    out1 = hashlib.sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    m._CACHE.clear() if hasattr(m, "_CACHE") else None
    rows2 = m.graph_level(graph, m.PARAMETERS)
    if rows2 is None:
        rows2 = m.compute_chunk(graph, list(range(graph["node_count"])), m.PARAMETERS)
    out2 = hashlib.sha256(json.dumps(rows2, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    t3 = time.perf_counter()
    orc = m.oracle(graph, rows, m.PARAMETERS)
    oracle_s = time.perf_counter() - t3
    mem = psutil.Process().memory_info()
    print(json.dumps({
        "method_id": method_id, "window": window, "nodes": graph["node_count"], "edges": graph["edge_count"],
        "rows": len(rows), "output_sha256_run1": out1, "output_sha256_run2": out2, "deterministic": out1 == out2,
        "graph_load_s": round(load_s, 3), "domain_inputs_and_check_s": round(attach_s, 3),
        "compute_s": round(compute_s, 3), "oracle_s": round(oracle_s, 3),
        "smoke_runtime_s": round(attach_s + compute_s, 3),
        "peak_rss_bytes": int(getattr(mem, "peak_wset", mem.rss)), "oracle": orc,
        "estimate": m.estimate_work(graph),
        "true_count": sum(1 for r in rows if r.get("is_articulation")) if method_id == "articulation" else None,
    }, default=str))


if __name__ == "__main__":
    main()
