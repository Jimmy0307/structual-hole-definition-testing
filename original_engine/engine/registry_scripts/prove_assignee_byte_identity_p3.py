"""P3 proof: the layer-aware plugins (v1.1.0) leave the assignee_projection output byte-identical.

For each of the 17 CALLABLE plugins, the frozen 2016 assignee binary graph (P1 manifest RSH_year_2016.json ->
P0 production_graph.load_assignee_binary_graph) is run twice, each in its own subprocess:
  * OLD = the pre-P3 plugin snapshot (sha256-listed in old_methods_sha256.txt in or next to --old-dir; taken before any P3 edit),
  * NEW = the current S\\methods plugin.
Rows are produced as the harness does (node plugins: compute_chunk over 4096-node chunks; pair / edge_list plugins:
graph_level) and hashed as the canonical JSONL of P0 cell_runner._jsonl_bytes (sort_keys, compact, ensure_ascii False).
PASS requires OLD sha == NEW sha == the canonical_content_sha256 of an accepted 2016 pilot (accepted\\<m>\\_pilot\\*\\
PILOT_ACCEPTANCE.json, read-only).  Accepted assignee cells are never recomputed or rewritten.

Writes only S\\registry\\ASSIGNEE_BYTE_IDENTITY_P3.csv.
Usage: "C:\\Program Files\\Python314\\python.exe" -B registry\\scripts\\prove_assignee_byte_identity_p3.py --old-dir <dir>
"""
from __future__ import annotations

import argparse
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
OUT = S / "registry" / "ASSIGNEE_BYTE_IDENTITY_P3.csv"
METHODS = [
    "Jaccard", "O_over_E_independence", "articulation", "association_strength", "bridges", "constraint_count",
    "constraint_fractional", "constraint_maximum_conjecture_binary", "constraint_minimum_binary", "cosine",
    "dyadic_component", "inclusion_index", "inverse_degree_effect", "normalized_constraint_binary", "redundancy",
    "three_term_decomposition", "triadic_quadratic_components",
]
CHUNK = 4096
FIELDS = ["method_id", "window_id", "old_plugin_sha256", "new_plugin_sha256", "old_plugin_version", "new_plugin_version",
          "old_rows", "new_rows", "old_canonical_sha256", "new_canonical_sha256", "old_eq_new",
          "pilot_canonical_sha256s", "new_eq_accepted_pilot", "new_domain_check", "new_estimate_keys",
          "old_seconds", "new_seconds", "status"]


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha(rows: list[dict]) -> str:
    h = hashlib.sha256()
    for row in rows:
        h.update(json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def child(method_id: str, methods_dir: str) -> dict:
    sys.dont_write_bytecode = True
    sys.path.insert(0, methods_dir)
    sys.path.append(str(P0_SRC))
    import importlib

    from production_graph import load_assignee_binary_graph

    plugin = importlib.import_module(method_id)
    if Path(plugin.__file__).resolve().parent != Path(methods_dir).resolve():
        raise RuntimeError(f"plugin imported from unexpected path {plugin.__file__}")
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    ge = manifest["graph_expectation"]
    t0 = time.perf_counter()
    graph = load_assignee_binary_graph(ge["node_file"], ge["edge_file"],
                                       expected_nodes=ge["node_count"], expected_edges=ge["edge_count"])
    graph = {**graph, "window_id": manifest["window_id"]}
    if hasattr(plugin, "attach_domain_inputs"):
        graph = plugin.attach_domain_inputs(graph, manifest["window_id"])
    failures = plugin.domain_check(graph)
    rows: list[dict] = []
    if not failures:
        level = getattr(plugin, "UNIT_LEVEL", "node")
        if level in ("pair", "edge_list"):
            rows = plugin.graph_level(graph, plugin.PARAMETERS)
        else:
            n = graph["node_count"]
            for lo in range(0, n, CHUNK):
                rows.extend(plugin.compute_chunk(graph, list(range(lo, min(n, lo + CHUNK))), plugin.PARAMETERS))
    return {"plugin_sha256": sha256(Path(plugin.__file__)), "plugin_version": plugin.PLUGIN_VERSION,
            "domain_check": ";".join(failures) or "PASS", "rows": len(rows), "canonical_sha256": canonical_sha(rows),
            "estimate_keys": sorted(plugin.estimate_work(graph)), "seconds": round(time.perf_counter() - t0, 2),
            "window_id": manifest["window_id"]}


def run_child(method_id: str, methods_dir: Path) -> dict:
    proc = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--child", method_id, str(methods_dir)],
                          capture_output=True, text=True, timeout=3600)
    if proc.returncode != 0:
        return {"error": proc.stderr[-2000:]}
    return json.loads(proc.stdout.strip().splitlines()[-1])


def pilot_shas(method_id: str) -> list[str]:
    found = set()
    for path in sorted((S / "accepted" / method_id / "_pilot").glob("*/PILOT_ACCEPTANCE.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        for out in record.get("accepted_outputs", []):
            if out.get("canonical_content_sha256"):
                found.add(out["canonical_content_sha256"])
    return sorted(found)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--old-dir")
    parser.add_argument("--child", nargs=2)
    args = parser.parse_args()
    if args.child:
        print(json.dumps(child(*args.child)))
        return 0
    old_dir = Path(args.old_dir)
    listed = {}
    sha_list = old_dir / "old_methods_sha256.txt"
    if not sha_list.is_file():
        sha_list = old_dir.parent / "old_methods_sha256.txt"
    for line in sha_list.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2:
            listed[parts[1].lstrip("*").split("/")[-1].split("\\")[-1]] = parts[0]
    out_rows = []
    for method_id in METHODS:
        snapshot = old_dir / f"{method_id}.py"
        if listed.get(snapshot.name) != sha256(snapshot):
            raise SystemExit(f"old snapshot sha mismatch for {snapshot.name}")
        old = run_child(method_id, old_dir)
        new = run_child(method_id, S / "methods")
        pilots = pilot_shas(method_id)
        ok_old_new = "error" not in old and "error" not in new and old["canonical_sha256"] == new["canonical_sha256"]
        ok_pilot = "error" not in new and new["canonical_sha256"] in pilots
        out_rows.append({
            "method_id": method_id, "window_id": new.get("window_id", ""),
            "old_plugin_sha256": old.get("plugin_sha256", ""), "new_plugin_sha256": new.get("plugin_sha256", ""),
            "old_plugin_version": old.get("plugin_version", ""), "new_plugin_version": new.get("plugin_version", ""),
            "old_rows": old.get("rows", ""), "new_rows": new.get("rows", ""),
            "old_canonical_sha256": old.get("canonical_sha256", old.get("error", "")),
            "new_canonical_sha256": new.get("canonical_sha256", new.get("error", "")),
            "old_eq_new": ok_old_new, "pilot_canonical_sha256s": ";".join(pilots), "new_eq_accepted_pilot": ok_pilot,
            "new_domain_check": new.get("domain_check", ""), "new_estimate_keys": ";".join(new.get("estimate_keys", [])),
            "old_seconds": old.get("seconds", ""), "new_seconds": new.get("seconds", ""),
            "status": "BYTE_IDENTICAL_PASS" if ok_old_new and ok_pilot else "FAIL",
        })
        print(method_id, out_rows[-1]["status"], flush=True)
    with OUT.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(out_rows)
    return 0 if all(r["status"] == "BYTE_IDENTICAL_PASS" for r in out_rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
