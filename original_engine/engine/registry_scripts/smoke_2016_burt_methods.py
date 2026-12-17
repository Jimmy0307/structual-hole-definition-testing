"""Smoke-check the Burt / EB20 plugins on the frozen 2016 assignee binary graph (not an accepted run).

Each method runs in its own subprocess so peak RSS is per method.  Writes only
S\\registry\\METHOD_SMOKE_2016_BURT.csv.  No result rows are persisted.

Usage: "C:\\Program Files\\Python314\\python.exe" -B registry\\scripts\\smoke_2016_burt_methods.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

S = Path(__file__).resolve().parents[2]
E = S.parent
MANIFEST = E / "p1_multi_method_expansion_20261207" / "manifests" / "RSH_year_2016.json"
P0_SRC = E / "p0_execution_unlock_20261207" / "src"
OUT = S / "registry" / "METHOD_SMOKE_2016_BURT.csv"
METHODS = [
    "constraint_count", "constraint_fractional", "redundancy", "normalized_constraint_binary", "constraint_minimum_binary",
    "constraint_maximum_conjecture_binary", "three_term_decomposition", "dyadic_component",
    "triadic_quadratic_components", "inverse_degree_effect",
]
CHUNK = 1024
FIELDS = ["method_id", "window_id", "manifest_path", "manifest_sha256", "node_file_sha256", "edge_file_sha256",
          "node_count", "edge_count", "isolate_count", "max_degree", "domain_check", "output_rows",
          "load_seconds", "attach_seconds", "domain_inputs_json", "compute_seconds_run1", "compute_seconds_run2", "deterministic_sha_match",
          "output_sha256", "oracle_seconds", "oracle_status", "oracle_checked_units", "oracle_max_abs_error",
          "oracle_tolerance", "oracle_method", "oracle_details_json", "estimate_work_json", "peak_rss_bytes",
          "plugin_sha256", "status"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def run_one(method_id: str) -> dict:
    import psutil

    sys.dont_write_bytecode = True
    sys.path.append(str(P0_SRC))
    sys.path.append(str(S / "methods"))
    from production_graph import load_assignee_binary_graph
    import importlib

    plugin = importlib.import_module(method_id)
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ge = manifest["graph_expectation"]
    t0 = time.perf_counter()
    graph = load_assignee_binary_graph(ge["node_file"], ge["edge_file"],
                                       expected_nodes=ge["node_count"], expected_edges=ge["edge_count"])
    load_s = time.perf_counter() - t0
    t0 = time.perf_counter()
    if hasattr(plugin, "attach_domain_inputs"):
        graph = plugin.attach_domain_inputs(graph, manifest["window_id"])
    attach_s = time.perf_counter() - t0
    failures = plugin.domain_check(graph)
    row = {"method_id": method_id, "window_id": manifest["window_id"], "manifest_path": str(MANIFEST),
           "manifest_sha256": sha256(MANIFEST), "node_file_sha256": sha256(Path(ge["node_file"])),
           "edge_file_sha256": sha256(Path(ge["edge_file"])), "node_count": graph["node_count"],
           "edge_count": graph["edge_count"], "isolate_count": graph["isolate_count"],
           "max_degree": graph["max_degree"], "domain_check": ";".join(failures) or "PASS",
           "load_seconds": round(load_s, 3), "attach_seconds": round(attach_s, 3),
           "domain_inputs_json": json.dumps([{k: f[k] for k in ("role", "path", "sha256")}
                                             for p in (graph.get("domain_inputs") or {}).values() for f in p["files"]]), "plugin_sha256": sha256(Path(plugin.__file__)),
           "estimate_work_json": json.dumps(plugin.estimate_work(graph), sort_keys=True)}
    if failures:
        row["status"] = "DOMAIN_FAIL"
        return row
    shas, times, rows = [], [], None
    n = graph["node_count"]
    for _ in range(2):
        t0 = time.perf_counter()
        rows = []
        for start in range(0, n, CHUNK):
            rows.extend(plugin.compute_chunk(graph, list(range(start, min(n, start + CHUNK))), plugin.PARAMETERS))
        times.append(time.perf_counter() - t0)
        shas.append(hashlib.sha256(json.dumps(rows, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest())
    t0 = time.perf_counter()
    result = plugin.oracle(graph, rows, plugin.PARAMETERS)
    row.update({
        "output_rows": len(rows), "compute_seconds_run1": round(times[0], 3), "compute_seconds_run2": round(times[1], 3),
        "deterministic_sha_match": shas[0] == shas[1], "output_sha256": shas[0],
        "oracle_seconds": round(time.perf_counter() - t0, 3), "oracle_status": result["status"],
        "oracle_checked_units": result["checked_units"], "oracle_max_abs_error": result["max_abs_error"],
        "oracle_tolerance": result["tolerance"], "oracle_method": result["method"],
        "oracle_details_json": json.dumps(result["details"], sort_keys=True),
        "peak_rss_bytes": psutil.Process().memory_info().peak_wset,
    })
    row["status"] = "SMOKE_PASS" if result["status"] == "PASS" and shas[0] == shas[1] else "SMOKE_FAIL"
    return row


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--one":
        print(json.dumps(run_one(sys.argv[2]), default=str))
        return 0
    results = []
    for method_id in METHODS:
        proc = subprocess.run([sys.executable, "-B", __file__, "--one", method_id], capture_output=True, text=True)
        if proc.returncode != 0:
            results.append({"method_id": method_id, "status": "SMOKE_ERROR",
                            "oracle_details_json": json.dumps({"stderr_tail": proc.stderr[-1500:]})})
        else:
            results.append(json.loads(proc.stdout.strip().splitlines()[-1]))
        print(method_id, results[-1].get("status"), results[-1].get("oracle_max_abs_error"), flush=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for r in results:
            writer.writerow({k: r.get(k, "") for k in FIELDS})
    return 0 if all(r.get("status") == "SMOKE_PASS" for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
