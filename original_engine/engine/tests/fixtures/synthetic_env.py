"""TEST-ONLY builder of a tiny synthetic upstream tree (P0-like graphs/receipts, queue, registry) in a temp dir.

The tree mirrors exactly the files the harness reads in production, so the production code paths run unchanged.
Nothing here touches the real P0/P1 folders; only P0's src is imported (read-only) for the graph loader.
"""
from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

import m2_fixture  # M2 (round 9): pinned synthetic effective-status view + sidecar

FIXTURES = Path(__file__).resolve().parent
SIDECAR = FIXTURES.parents[1]
HARNESS = SIDECAR / "harness"
SUPERVISOR = SIDECAR / "supervisor"
PLUGINS = FIXTURES / "plugins"
PYTHON = r"C:\Program Files\Python314\python.exe"

for p in (str(HARNESS), str(SUPERVISOR)):
    if p not in sys.path:
        sys.path.insert(0, p)

WINDOWS = ("year_2016", "year_2017", "year_2018")
LANE_METHODS = ("dummy_degree", "dummy_oraclefail", "dummy_domainfail", "dummy_pairs", "dummy_ineligible")
QUEUE_COLUMNS = [
    "queue_id", "family", "method_id", "network_layer", "window", "status", "method_validation_gate",
    "cohort_id_post_correction", "cohort_fingerprint_sha256_post_correction", "network_fingerprint_sha256_post_correction",
    "current_blocking_gates", "status_post_correction", "status_after_p1", "p1_accepted_result_path", "p1_accepted_result_sha256",
]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _sha_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _graph(window: str, nodes: int) -> tuple[list[str], list[tuple[str, str]]]:
    rng = random.Random(window)
    ids = [f"A{window[-4:]}_{i:03d}" for i in range(nodes)]
    edges = set()
    for i in range(nodes - 2):  # last two nodes stay isolates
        for j in range(i + 1, nodes - 2):
            if rng.random() < 0.3:
                edges.add((ids[i], ids[j]))
    return ids, sorted(edges)


def _write_graph(base: Path, window: str, nodes: int) -> dict[str, Any]:
    ids, edges = _graph(window, nodes)
    degree = {n: 0 for n in ids}
    for u, v in edges:
        degree[u] += 1
        degree[v] += 1
    gdir = base / "graphs" / window
    gdir.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.table({"node_id": ids, "degree": [degree[n] for n in ids], "constraint": [None] * len(ids)},
                            schema=pa.schema([("node_id", pa.string()), ("degree", pa.int64()), ("constraint", pa.float64())])),
                   gdir / "NODE_LEVEL_CORE.parquet")
    pq.write_table(pa.table({"node_u": [u for u, _ in edges], "node_v": [v for _, v in edges],
                             "projection": ["binary_joint_assignee_undirected"] * len(edges), "binary_edge": [True] * len(edges)}),
                   gdir / "PROJECTION_EDGES.parquet")
    network_fp = _sha(f"network:{window}")
    (gdir / "EXECUTION_RECEIPT.json").write_text(json.dumps({"fingerprint_sha256": network_fp}), encoding="utf-8")
    return {"window": window, "node_count": len(ids), "edge_count": len(edges), "isolates": sum(1 for n in ids if degree[n] == 0),
            "max_degree": max(degree.values()), "network_fp": network_fp, "cohort_fp": _sha(f"cohort:{window}"), "gdir": gdir}


def build(tmp: Path, plugins: tuple[str, ...] = ("dummy_degree",), nodes: int = 14, supervisor: dict[str, Any] | None = None,
          extra: dict[str, Any] | None = None) -> dict[str, Any]:
    up = tmp / "upstream"
    root = tmp / "S"
    (root / "methods").mkdir(parents=True)
    release = up / "release" / "DATA_RELEASE_BINDING_RECEIPT.json"
    release.parent.mkdir(parents=True)
    release.write_text(json.dumps({"status": "PASS_FOR_ARCHIVE_SOURCE_AND_DATA_CUTOFF", "release_date": "2026-04-14",
                                   "data_as_of": "2025-12-31"}), encoding="utf-8")
    graphs = [_write_graph(up, w, nodes) for w in WINDOWS]
    cohort_csv = up / "COHORT_WINDOW_FINGERPRINTS.csv"
    with cohort_csv.open("w", newline="", encoding="utf-8") as s:
        w = csv.writer(s)
        w.writerow(["cohort_id", "window_id", "patent_count", "sorted_patent_id_sha256", "status"])
        for g in graphs:
            w.writerow(["ALL_UTILITY", g["window"], 1000, g["cohort_fp"], "PASS"])
    graph_manifest = up / "GRAPH_FINGERPRINT_MANIFEST.csv"
    with graph_manifest.open("w", newline="", encoding="utf-8") as s:
        w = csv.writer(s)
        w.writerow(["window_id", "network_layer", "historical_network_fingerprint", "cohort_fingerprint", "status"])
        for g in graphs:
            w.writerow([g["window"], "assignee_projection", g["network_fp"], g["cohort_fp"], "NETWORK_PASS_REBOUND_ACCEPTED_CORE"])
    for g in graphs:
        p0m = up / "p0" / "cell_manifests" / f"{g['window']}.json"
        p0m.parent.mkdir(parents=True, exist_ok=True)
        p0m.write_text(json.dumps({
            "network_fingerprint_sha256": g["network_fp"], "cohort_fingerprint_sha256": g["cohort_fp"],
            "release": {"product": "TEST", "release_date": "2026-04-14", "data_as_of": "2025-12-31",
                        "status": "PASS_FOR_ARCHIVE_SOURCE_AND_DATA_CUTOFF", "source_receipt_path": str(release),
                        "source_receipt_sha256": _sha_file(release)},
            "cohort_binding": {"cohort_id": "ALL_UTILITY", "fingerprint_manifest_path": str(cohort_csv),
                               "fingerprint_sha256": g["cohort_fp"], "patent_count": 1000, "window_id": g["window"]},
            "graph_expectation": {"node_file": str(g["gdir"] / "NODE_LEVEL_CORE.parquet"), "edge_file": str(g["gdir"] / "PROJECTION_EDGES.parquet"),
                                  "graph_execution_receipt_path": str(g["gdir"] / "EXECUTION_RECEIPT.json"),
                                  "graph_manifest_path": str(graph_manifest), "node_count": g["node_count"], "edge_count": g["edge_count"],
                                  "isolate_count": g["isolates"], "max_degree": g["max_degree"], "network_fingerprint_sha256": g["network_fp"]},
        }), encoding="utf-8")
        acc = up / "p0" / "accepted" / g["window"] / "ACCEPTED_PRODUCTION_RESULT.json"
        acc.parent.mkdir(parents=True, exist_ok=True)
        acc.write_text(json.dumps({"status": "ACCEPTED_PRODUCTION_RESULT", "production_graph": True, "window_id": g["window"],
                                   "network_fingerprint_sha256": g["network_fp"]}), encoding="utf-8")
    queue = up / "QUEUE_12.csv"
    rows = []
    by_window = {g["window"]: g for g in graphs}
    for method in LANE_METHODS:
        # C1 fix, coordinator ruling R2 (round-8 rules 2 + 3): a pilot must be a window WITH a queue row (its accept is
        # that window's production result); a pilot-only 2016 cell is never chosen, so the fixture lane holds a 2016 row
        for window in WINDOWS:
            g = by_window[window]
            rows.append({"queue_id": f"FX|{method}|assignee_projection|{window}", "family": "FX", "method_id": method,
                         "network_layer": "assignee_projection", "window": window, "status": "BLOCKED", "method_validation_gate": "PASS",
                         "cohort_id_post_correction": "ALL_UTILITY", "cohort_fingerprint_sha256_post_correction": g["cohort_fp"],
                         "network_fingerprint_sha256_post_correction": g["network_fp"], "current_blocking_gates": "RESOURCE;EXECUTOR",
                         "status_post_correction": "BLOCKED", "status_after_p1": "BLOCKED", "p1_accepted_result_path": "",
                         "p1_accepted_result_sha256": ""})
    for status, qid in (("ACCEPTED_PRODUCTION_RESULT", "F01|local_constraint|assignee_projection|year_2017"),
                        ("ACCEPTED_PRODUCTION_RESULT", "F03|RSH_weighted|assignee_projection|year_2017"),
                        ("REUSE_ACCEPTED", "F02|old_reuse|assignee_projection|year_2017")):
        rows.append({**{c: "" for c in QUEUE_COLUMNS}, "queue_id": qid, "method_id": qid.split("|")[1], "network_layer": "assignee_projection",
                     "window": "year_2017", "status_after_p1": status, "p1_accepted_result_path": "C:/elsewhere/ACCEPTED.json" if status.startswith("ACC") else ""})
    with queue.open("w", newline="", encoding="utf-8") as s:
        w = csv.DictWriter(s, fieldnames=QUEUE_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    registry = up / "REGISTRY.csv"
    with registry.open("w", newline="", encoding="utf-8") as s:
        w = csv.writer(s)
        w.writerow(["method_id", "inventory_status", "formula_status", "closure_validation_status"])
        for m in LANE_METHODS:
            closure = "BASELINE_STATUS_CARRIED_OR_EXCEPTION" if m == "dummy_ineligible" else "PASS_METHOD_SPECIFIC"
            w.writerow([m, "IMPLEMENTED_VALIDATED", "VERIFIED", closure])
    attach = up / "ATTACHED_COUNTS.bin"
    attach.write_bytes(b"synthetic counts\n")
    install_plugins(root, plugins)
    cfg = {
        "root": str(root), "methods_dir": str(root / "methods"), "queue_path": str(queue), "queue_sha256": _sha_file(queue),
        "registry_path": str(registry), "registry_sha256": _sha_file(registry), "p0_root": str(up / "p0"),
        "pilot_window": "year_2016", "production_graph": False, "checkpoint_chunk_nodes": 4,
        # never the real S addendum: test envs use their own (absent unless written => fail closed, no pin)
        "registry_addendum_path": str(root / "methods_decisions" / "REGISTRY_ADDENDUM_P3_V2.csv"), "registry_addendum_sha256": "",
        "supervisor": {"poll_seconds": 0.2, "heartbeat_seconds": 1.0, "plan_seconds": 0.5, "backoff_base_seconds": 0.2,
                       "snapshot_min_interval_seconds": 0.0, "python_exe": PYTHON, "max_parallel": 2, "disk_recheck_seconds": 1.0,
                       **(supervisor or {})},
        **(extra or {}),
    }
    cfg = m2_fixture.attach(cfg)  # M2: the staged guard fails closed without a pinned view for this queue
    config_path = tmp / "config.json"
    config_path.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    return {"tmp": tmp, "root": root, "upstream": up, "config": config_path, "cfg": cfg, "queue": queue, "attach": attach}


def install_plugins(root: Path, plugins: tuple[str, ...]) -> None:
    methods = root / "methods"
    methods.mkdir(parents=True, exist_ok=True)
    shutil.copy2(PLUGINS / "_dummy_common.py", methods / "_dummy_common.py")
    for name in plugins:
        shutil.copy2(PLUGINS / f"{name}.py", methods / f"{name}.py")


def tree_digest(path: Path) -> dict[str, str]:
    return {str(p.relative_to(path)): _sha_file(p) for p in sorted(path.rglob("*")) if p.is_file()}


def child_env(env: dict[str, Any], **extra: str) -> dict[str, str]:
    import os

    out = dict(os.environ)
    out["SHB_TEST_ATTACH_FILE"] = str(env["attach"])
    out.update(extra)
    return out


def run_script(env: dict[str, Any], script: str, *args: str, extra_env: dict[str, str] | None = None,
               timeout: float = 300) -> subprocess.CompletedProcess:
    """Run a harness script (production CLI) against the synthetic config."""
    folder = SUPERVISOR if script == "supervisor.py" else HARNESS
    cmd = [PYTHON, "-B", str(folder / script), *args, "--config", str(env["config"])]
    return subprocess.run(cmd, capture_output=True, text=True, env=child_env(env, **(extra_env or {})), timeout=timeout,
                          cwd=str(env["tmp"]))


def latest_manifest(env: dict[str, Any], method_id: str, window_id: str) -> Path:
    import shb_cells as cells

    latest = cells.latest_complete(Path(env["root"]), method_id, window_id)
    assert latest is not None and latest[2] == "MANIFEST", (method_id, window_id, latest)
    return latest[1] / cells.MANIFEST_NAME


def read(path: Path) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))
