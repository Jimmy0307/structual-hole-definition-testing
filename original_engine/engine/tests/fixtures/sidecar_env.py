"""TEST-ONLY synthetic sidecar networks (NETWORK_ARTIFACT_CONTRACT_V1) on top of synthetic_env.build().

Layers (all three graph types) are written to <tmp>\\S\\networks\\<layer>\\<window>\\ with a receipt and a manifest
shard; the synthetic queue gains NETWORK;RESOURCE;EXECUTOR rows (legacy "2016" label + year_2017/2018, empty
network fingerprint), the registry gains the layer plugins, and an optional P3 registry addendum is written.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

import m2_fixture  # M2 (round 9)
import synthetic_env as se

LAYERS = {
    "inventor_projection": "one_mode_undirected",
    "citation_directed": "one_mode_directed",
    "inventor_patent_incidence": "two_mode",
    "CPC_group_projection": "one_mode_undirected",
}
# CPC_group_projection has no PASS 2016 network: its pilot falls back to the earliest PASS annual window (year_2017)
BUILT = {"inventor_projection": ("year_2016", "year_2017"), "citation_directed": ("year_2016", "year_2017"),
         "inventor_patent_incidence": ("year_2016", "year_2017"), "CPC_group_projection": ("year_2017", "year_2018")}
ROWS = {  # method -> [(layer, queue window label)]
    "dummy_layer_und": [("inventor_projection", "2016"), ("inventor_projection", "year_2017"),
                        ("CPC_group_projection", "2016"), ("CPC_group_projection", "year_2017"), ("CPC_group_projection", "year_2018")],
    "dummy_layer_dir": [("citation_directed", "2016"), ("citation_directed", "year_2017")],
    "dummy_layer_two": [("inventor_patent_incidence", "2016"), ("inventor_patent_incidence", "year_2017")],
    "dummy_addendum": [("inventor_projection", "2016"), ("inventor_projection", "year_2017")],
    "dummy_degree": [("inventor_projection", "year_2017")],  # plugin without network_layers -> layer not declared
}
SIDECAR_PLUGINS = ("dummy_degree", "dummy_layer_und", "dummy_layer_dir", "dummy_layer_two", "dummy_addendum")


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_file(path: Path) -> str:
    return _sha_bytes(path.read_bytes())


def _record(path: Path, rows: int) -> dict[str, Any]:
    return {"path": str(path), "sha256": _sha_file(path), "bytes": path.stat().st_size, "rows": rows,
            "canonical_content_sha256": _sha_file(path)}


def _nodes(n: int, layer: str, window: str) -> list[str]:
    return [f"{layer[:3].upper()}{window[-4:]}_{i:03d}" for i in range(n)]


def write_network(root: Path, layer: str, window: str, cohort_fp: str, n: int = 12, subdir: str = "",
                  built_utc: str = "2026-12-08T00:00:00Z") -> dict[str, Any]:
    graph_type = LAYERS[layer]
    rng = random.Random(f"{layer}:{window}")
    ids = _nodes(n, layer, window)
    out = root / "networks" / layer / window / subdir if subdir else root / "networks" / layer / window
    out.mkdir(parents=True, exist_ok=True)
    counts: dict[str, Any] = {"arc_count": None, "incidence_rows": None}
    outputs = []
    if graph_type == "one_mode_undirected":
        edges = sorted({(i, j) for i in range(n - 2) for j in range(i + 1, n - 2) if rng.random() < 0.35})
        degree = [0] * n
        for u, v in edges:
            degree[u] += 1
            degree[v] += 1
        pq.write_table(pa.table({"u": pa.array([u for u, _ in edges], pa.int32()), "v": pa.array([v for _, v in edges], pa.int32()),
                                 "shared_patent_count": pa.array([1] * len(edges), pa.int64())}), out / "EDGES.parquet")
        outputs.append(_record(out / "EDGES.parquet", len(edges)))
        membership = [max(d, 1) for d in degree]
        edge_count = len(edges)
    elif graph_type == "one_mode_directed":
        arcs = sorted({(i, j) for i in range(n) for j in range(n) if i != j and rng.random() < 0.2})
        nbrs = [set() for _ in range(n)]
        for s, d in arcs:
            nbrs[s].add(d)
            nbrs[d].add(s)
        degree = [len(x) for x in nbrs]
        pq.write_table(pa.table({"src": pa.array([s for s, _ in arcs], pa.int32()), "dst": pa.array([d for _, d in arcs], pa.int32()),
                                 "arc_count": pa.array([1] * len(arcs), pa.int64())}), out / "ARCS.parquet")
        outputs.append(_record(out / "ARCS.parquet", len(arcs)))
        membership = [1] * n
        edge_count = len(arcs)
        counts["arc_count"] = len(arcs)
    else:
        patents = [f"P{window[-4:]}{k:04d}" for k in range(8)]
        pairs = sorted({(p, i) for p in patents for i in range(n) if rng.random() < 0.3} | {(patents[i % 8], i) for i in range(n)})
        degree = [0] * n
        for _, i in pairs:
            degree[i] += 1
        pq.write_table(pa.table({"patent_id": pa.array([p for p, _ in pairs], pa.string()),
                                 "node_index": pa.array([i for _, i in pairs], pa.int32())}), out / "INCIDENCE.parquet")
        outputs.append(_record(out / "INCIDENCE.parquet", len(pairs)))
        membership = degree
        edge_count = len(pairs)
        counts["incidence_rows"] = len(pairs)
    pq.write_table(pa.table({"node_index": pa.array(list(range(n)), pa.int32()), "node_id": pa.array(ids, pa.string()),
                             "membership_count": pa.array(membership, pa.int64()), "degree": pa.array(degree, pa.int32()),
                             "strength_count": pa.array([0] * n, pa.int64())}), out / "NODES.parquet")
    outputs.insert(0, _record(out / "NODES.parquet", n))
    counts.update(node_count=n, edge_count=edge_count, isolate_count=sum(1 for d in degree if d == 0), max_degree=max(degree))
    fp = _sha_bytes(json.dumps([layer, window, [o["sha256"] for o in outputs]]).encode())
    receipt = {
        "schema": "shb-sidecar-network-receipt/1", "network_layer": layer, "window_id": window, "graph_type": graph_type,
        "status": "NETWORK_PASS_BUILT_SIDECAR", "semantic_contract": {"source_docs": [], "fractional_rule": None},
        "cohort": {"cohort_id": "ALL_UTILITY", "sorted_patent_id_sha256": cohort_fp, "patent_count": 1000,
                   "recomputed_sorted_patent_id_sha256": cohort_fp},
        "inputs": [], "builder": {"code": [], "parameters": {}}, "outputs": outputs, "counts": counts,
        "qa": {"rebuild_identical": True}, "network_fingerprint_sha256": fp,
    }
    receipt_path = out / "NETWORK_RECEIPT.json"
    receipt_path.write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    return {"network_layer": layer, "window_id": window, "graph_type": graph_type, "status": "NETWORK_PASS_BUILT_SIDECAR",
            "receipt_path": str(receipt_path), "receipt_sha256": _sha_file(receipt_path), "network_fingerprint_sha256": fp,
            "cohort_sorted_patent_id_sha256": cohort_fp, "node_count": n, "edge_count": edge_count,
            "isolate_count": counts["isolate_count"], "max_degree": counts["max_degree"],
            "built_utc": built_utc, "builder_id": "test"}


MANIFEST_COLUMNS = ["network_layer", "window_id", "graph_type", "status", "receipt_path", "receipt_sha256",
                    "network_fingerprint_sha256", "cohort_sorted_patent_id_sha256", "node_count", "edge_count",
                    "isolate_count", "max_degree", "built_utc", "builder_id"]


def append_manifest(root: Path, rows: list[dict[str, Any]], shard: str = "test") -> Path:
    path = root / "networks" / f"NETWORK_MANIFEST_{shard}.csv"
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=MANIFEST_COLUMNS, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerows(rows)
    return path


def cohort_fp(window: str) -> str:
    return hashlib.sha256(f"cohort:{window}".encode()).hexdigest()  # same rule as synthetic_env


def build(tmp: Path, plugins: tuple[str, ...] = SIDECAR_PLUGINS, addendum: bool = True, rows: dict | None = None,
          extra: dict[str, Any] | None = None) -> dict[str, Any]:
    env = se.build(tmp, plugins=plugins, extra=extra)
    root = Path(env["root"])
    manifest_rows = [write_network(root, layer, window, cohort_fp(window)) for layer, windows in BUILT.items() for window in windows]
    append_manifest(root, manifest_rows)
    # queue: append sidecar rows (frozen-queue columns; empty network fingerprint like the real 6394 rows)
    queue = Path(env["queue"])
    with queue.open("r", newline="", encoding="utf-8") as stream:
        existing = list(csv.DictReader(stream))
    for method, entries in (rows or ROWS).items():
        for layer, label in entries:
            window = "year_2016" if label == "2016" else label
            existing.append({**{c: "" for c in se.QUEUE_COLUMNS}, "queue_id": f"FX|{method}|{layer}|{label}", "family": "FX",
                             "method_id": method, "network_layer": layer, "window": label, "status": "BLOCKED",
                             "method_validation_gate": "PASS", "cohort_id_post_correction": "ALL_UTILITY",
                             "cohort_fingerprint_sha256_post_correction": cohort_fp(window),
                             "network_fingerprint_sha256_post_correction": "", "current_blocking_gates": "NETWORK;RESOURCE;EXECUTOR",
                             "status_post_correction": "BLOCKED", "status_after_p1": "BLOCKED"})
    with queue.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=se.QUEUE_COLUMNS)
        writer.writeheader()
        writer.writerows(existing)
    registry = Path(env["cfg"]["registry_path"])
    with registry.open("a", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        for method in ("dummy_layer_und", "dummy_layer_dir", "dummy_layer_two"):
            writer.writerow([method, "IMPLEMENTED_VALIDATED", "VERIFIED", "PASS_METHOD_SPECIFIC"])
        writer.writerow(["dummy_addendum", "IMPLEMENTED_VALIDATED", "VERIFIED", "BASELINE_STATUS_CARRIED_OR_EXCEPTION"])
    cfg = {**env["cfg"], "queue_sha256": _sha_file(queue), "registry_sha256": _sha_file(registry),
           "cohort_csv_path": str(Path(env["upstream"]) / "COHORT_WINDOW_FINGERPRINTS.csv"),
           "addendum_method_allowlist": ["dummy_addendum"]}
    if addendum and "dummy_addendum" in plugins:
        cfg["registry_addendum_sha256"] = write_addendum(env, [addendum_row(env)])
    cfg = m2_fixture.attach(cfg)  # M2: queue rewritten above -> re-pin the synthetic effective-status view
    Path(env["config"]).write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return {**env, "cfg": cfg, "manifest_rows": manifest_rows}


ADDENDUM_COLUMNS = ["method_id", "inventory_status", "formula_status", "closure_validation_status", "network_layer",
                    "evidence_path", "evidence_sha256", "plugin_path", "plugin_sha256", "test_path", "test_sha256",
                    "additional_test_paths", "additional_test_sha256", "native_code_path", "native_code_sha256",
                    "native_sha256", "formula_source", "base_registry_sha256", "created_utc"]


def addendum_row(env: dict[str, Any], **overrides: str) -> dict[str, str]:
    """A fully verifiable V2 addendum row for dummy_addendum on inventor_projection (files created as needed)."""
    root = Path(env["root"])
    decisions = root / "methods_decisions"
    (decisions / "evidence").mkdir(parents=True, exist_ok=True)
    evidence = decisions / "evidence" / "dummy_addendum_closure.json"
    evidence.write_text(json.dumps({"method_id": "dummy_addendum", "verdict": "PASS"}), encoding="utf-8")
    test = root / "tests" / "test_method_dummy_addendum.py"
    test.parent.mkdir(parents=True, exist_ok=True)
    test.write_text("def test_placeholder():\n    assert True\n", encoding="utf-8")
    native = Path(env["attach"])
    native2 = root / "methods_decisions" / "native" / "dummy_native_core.py"  # a second executed native file
    native2.parent.mkdir(parents=True, exist_ok=True)
    native2.write_text("CORE = 1\n", encoding="utf-8")
    extra_test = root / "methods_decisions" / "evidence" / "test_dummy_addendum_source_example.py"
    extra_test.write_text("def test_source_example():\n    assert 1 == 1\n", encoding="utf-8")
    method = overrides.get("method_id", "dummy_addendum")
    row = {"method_id": method, "inventory_status": "IMPLEMENTED_VALIDATED", "formula_status": "VERIFIED",
           "closure_validation_status": "PASS_METHOD_SPECIFIC_P3_ADDENDUM", "network_layer": "inventor_projection",
           "evidence_path": "evidence/dummy_addendum_closure.json", "evidence_sha256": _sha_file(evidence),
           "plugin_path": f"methods/{method}.py", "plugin_sha256": _sha_file(root / "methods" / f"{method}.py"),
           "test_path": "tests/test_method_dummy_addendum.py", "test_sha256": _sha_file(test),
           "additional_test_paths": "evidence/test_dummy_addendum_source_example.py",
           "additional_test_sha256": _sha_file(extra_test),
           "native_code_path": f"{native};native/dummy_native_core.py",
           "native_code_sha256": f"{_sha_file(native)};{_sha_file(native2)}",
           "native_sha256": json.dumps({native.name: _sha_file(native), native2.name: _sha_file(native2)}),
           "formula_source": "synthetic",
           "base_registry_sha256": _sha_file(Path(env["cfg"]["registry_path"])), "created_utc": "2026-12-09T00:00:00Z"}
    return {**row, **overrides}


def write_addendum(env: dict[str, Any], rows: list[dict[str, str]]) -> str:
    """Write S/methods_decisions/REGISTRY_ADDENDUM_P3_V2.csv; returns its sha256 (the pin)."""
    path = Path(env["root"]) / "methods_decisions" / "REGISTRY_ADDENDUM_P3_V2.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=ADDENDUM_COLUMNS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return _sha_file(path)


def load_cfg(env: dict[str, Any]) -> dict[str, Any]:
    import shb_config  # noqa: PLC0415

    return shb_config.load_config(env["config"])
