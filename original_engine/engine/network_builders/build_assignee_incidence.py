"""Materialise assignee_patent_incidence (two_mode) in NETWORK_ARTIFACT_CONTRACT_V1 format.

Rebind only: input is the existing hashed R/temporal_assignee/windows/<w>/INCIDENCE.parquet
(read-only). No raw rebuild. Each window runs in its own subprocess so that the
measured peak RSS is per window. Resumable: a window whose receipt verifies is skipped.

Usage:
  python -B build_assignee_incidence.py --all
  python -B build_assignee_incidence.py --window year_2016
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netcommon as nc  # noqa: E402

LAYER = "assignee_patent_incidence"
GRAPH_TYPE = "two_mode"
SOURCE_ROOT = nc.REV / "temporal_assignee" / "windows"
NODE_COLS = ["node_index", "node_id", "membership_count", "degree", "strength_count"]
INC_COLS = ["patent_id", "node_index"]


def expected_inputs() -> dict[str, dict]:
    with nc.VALIDATED_INPUT_MANIFEST.open("r", encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if r["network_layer"] == LAYER]
    out = {}
    for r in rows:
        out[r["canonical_window"]] = {"queue_window_label": r["queue_window_label"],
                                      "sha256": r["graph_files_sha256"], "node_count": int(r["node_count"]),
                                      "est_incidence_rows": int(r["est_incidence_rows"])}
    return out


def _excerpt(path: Path, starts: tuple[str, ...]) -> list[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [ln for ln in lines if ln.startswith(starts)]


def semantic_contract() -> dict:
    frozen = json.loads(nc.FROZEN_V2_JSON.read_text(encoding="utf-8"))
    mc_rows = _excerpt(nc.MEASUREMENT_CONTRACT, ("| Assignee projection", "| Native two-mode"))
    protocol = nc.NETWORK_PROTOCOL.read_text(encoding="utf-8").split("\n\n")
    return {
        "source_docs": [
            nc.source_doc(nc.MEASUREMENT_CONTRACT, "s2 Network layers and construction rules (Assignee projection; Native two-mode rows)"),
            nc.source_doc(nc.FROZEN_V2_JSON, "network_layers.assignee; joins_and_quality.entity_incidence"),
            nc.source_doc(nc.NETWORK_PROTOCOL, "paragraphs 2-3 (incidence dedup; native two-mode)"),
            nc.source_doc(nc.ARTIFACT_CONTRACT, "s2 two_mode file layout"),
        ],
        "contract_text": {
            "01_FINAL_MEASUREMENT_CONTRACT.md_s2": mc_rows,
            "FROZEN_V2.network_layers.assignee": frozen["network_layers"]["assignee"],
            "FROZEN_V2.joins_and_quality.entity_incidence": frozen["joins_and_quality"]["entity_incidence"],
            "NETWORK_CONSTRUCTION_PROTOCOL.md_para": [p for p in protocol if "incidence" in p or "Native" in p],
        },
        "node_universe": "Observed disambiguated assignee entities (assignee_id) on >=1 ALL_UTILITY patent of the window; actor side only",
        "projection_rule": "none (native two-mode patent x assignee incidence; not substituted by projection)",
        "binary_edge_rule": "incidence pair (patent_id, assignee) exists iff the relation is observed; exact patent-assignee duplicates deduplicated",
        "directed": False,
        "weights": [],
        "fractional_rule": None,
        "window_membership_rule": "patent grant_year (corrected from g_patent.patent_date) in window years; ALL_UTILITY cohort",
        "cpc_variant": None,
    }


def build_tables(window_id: str, cohort_ids: list[str]):
    """Pure transformation from the source incidence file to contract tables (returns tables + facts)."""
    import numpy as np
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    src = SOURCE_ROOT / window_id / "INCIDENCE.parquet"
    t = pq.read_table(src, columns=["patent_id", "entity_id", "assignee_id", "grant_year"])
    if t["patent_id"].null_count or t["entity_id"].null_count:
        raise ValueError("NULL_IDS_IN_SOURCE_INCIDENCE")
    if not pc.all(pc.equal(t["entity_id"], t["assignee_id"])).as_py():
        raise ValueError("ENTITY_ID_NE_ASSIGNEE_ID")
    years = set(pc.unique(t["grant_year"]).to_pylist())
    if not years <= set(nc.WINDOWS[window_id]):
        raise ValueError(f"GRANT_YEAR_OUTSIDE_WINDOW:{sorted(years)}")
    cohort_arr = pa.array(cohort_ids, type=pa.string())
    in_cohort = pc.is_in(t["patent_id"].combine_chunks().cast(pa.string()), value_set=cohort_arr)
    outside = int(t.num_rows - pc.sum(in_cohort).as_py())
    if outside:
        raise ValueError(f"INCIDENCE_PATENT_OUTSIDE_COHORT:{outside}")

    pat = t["patent_id"].combine_chunks().cast(pa.string())
    ent = t["entity_id"].combine_chunks().cast(pa.string())
    node_ids = pc.unique(ent)
    node_ids = node_ids.take(pc.sort_indices(node_ids))
    node_index = pc.index_in(ent, value_set=node_ids).cast(pa.int32())
    inc = pa.table({"patent_id": pat, "node_index": node_index})
    inc = inc.take(pc.sort_indices(inc, sort_keys=[("patent_id", "ascending"), ("node_index", "ascending")]))
    raw_rows = inc.num_rows
    # Uniqueness check on sorted pairs (vectorised neighbour comparison).
    p = inc["patent_id"].combine_chunks()
    v = inc["node_index"].combine_chunks()
    dup = 0
    if raw_rows > 1:
        same_p = pc.equal(p.slice(1), p.slice(0, raw_rows - 1))
        same_v = pc.equal(v.slice(1), v.slice(0, raw_rows - 1))
        dup = int(pc.sum(pc.and_(same_p, same_v)).as_py() or 0)
    if dup:
        raise ValueError(f"DUPLICATE_INCIDENCE_PAIRS:{dup}")

    n = len(node_ids)
    deg = np.bincount(v.to_numpy(zero_copy_only=False), minlength=n).astype(np.int64)
    nodes = pa.table({
        "node_index": pa.array(np.arange(n, dtype=np.int32)),
        "node_id": node_ids,
        "membership_count": pa.array(deg, type=pa.int64()),
        "degree": pa.array(deg.astype(np.int32), type=pa.int32()),
        "strength_count": pa.array(np.zeros(n, dtype=np.int64)),
    })
    facts = {"source_rows": t.num_rows, "observed_patents": len(pc.unique(pat)),
             "cohort_patents_without_assignee": len(cohort_ids) - len(pc.unique(pat))}
    return nodes, inc, facts


def write_parquet(table, path: Path) -> None:
    import pyarrow.parquet as pq
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp, compression="zstd", write_statistics=True)
    tmp.replace(path)


def qa_checks(nodes, inc) -> dict:
    """Independent recounts (numpy) against the written tables."""
    import numpy as np
    v = inc["node_index"].to_numpy()
    n = nodes.num_rows
    recount = np.bincount(v, minlength=n)
    deg = nodes["degree"].to_numpy()
    mem = nodes["membership_count"].to_numpy()
    ids = nodes["node_id"].to_pylist()
    return {
        "no_self_loops": True,
        "u_lt_v": None,
        "degree_matches_edges": bool((recount == deg).all()),
        "strength_matches_edges": bool((nodes["strength_count"].to_numpy() == 0).all()),
        "membership_matches_incidence": bool((mem == recount).all() and int(mem.sum()) == inc.num_rows),
        "node_index_is_rank": bool((nodes["node_index"].to_numpy() == np.arange(n)).all() and ids == sorted(ids)),
        "node_index_in_range": bool(v.min() >= 0 and v.max() < n) if len(v) else True,
        "no_isolated_actor": bool((deg > 0).all()),
        "recount_check": "numpy bincount of INCIDENCE.node_index equals NODES.degree and membership_count; sum equals incidence rows",
    }


def build_window(window_id: str) -> dict:
    t0 = time.perf_counter()
    out_dir = nc.NETWORKS / LAYER / window_id
    receipt_path = out_dir / "NETWORK_RECEIPT.json"
    ok, why = nc.verify_receipt(receipt_path)
    if ok:
        return {"window_id": window_id, "status": "SKIPPED_RECEIPT_VERIFIED"}

    exp = expected_inputs()[window_id]
    src = SOURCE_ROOT / window_id / "INCIDENCE.parquet"
    fps = nc.load_cohort_fingerprints()
    cohort_sha = fps[window_id]["sorted_patent_id_sha256"]
    estimate = int(src.stat().st_size * 1.2) + 50 * 1024 ** 2
    disk_ok, free_before = nc.disk_preflight(estimate)
    if not disk_ok:
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BLOCKED_RESOURCE:DISK_RESERVE_12GB", cohort_sha)
        return {"window_id": window_id, "status": "BLOCKED_RESOURCE:DISK_RESERVE_12GB", "free": free_before}

    src_sha = nc.sha256_file(src)
    if src_sha != exp["sha256"]:
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BLOCKED_INPUT:SOURCE_INCIDENCE_SHA256_MISMATCH", cohort_sha)
        return {"window_id": window_id, "status": "BLOCKED_INPUT:SOURCE_INCIDENCE_SHA256_MISMATCH"}

    by_year = nc.load_cohort_ids_by_year()
    cohort_ids = nc.window_cohort(by_year, nc.WINDOWS[window_id])
    del by_year
    cohort = nc.verify_window_cohort(window_id, cohort_ids, fps)
    if not cohort["match"]:
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BUILD_FAILED:COHORT_FINGERPRINT_MISMATCH", cohort_sha)
        return {"window_id": window_id, "status": "BUILD_FAILED:COHORT_FINGERPRINT_MISMATCH"}

    nodes, inc, facts = build_tables(window_id, cohort_ids)
    node_hash = nc.canonical_table_sha256(nodes, NODE_COLS)
    inc_hash = nc.canonical_table_sha256(inc, INC_COLS)
    qa = qa_checks(nodes, inc)
    del nodes, inc

    # Independent second build (fresh read of the source) into a temp folder.
    tmp_dir = nc.NETWORKS / "_rebuild_tmp" / LAYER / window_id
    tmp_dir.mkdir(parents=True, exist_ok=True)
    nodes2, inc2, _ = build_tables(window_id, cohort_ids)
    write_parquet(nodes2, tmp_dir / "NODES.parquet")
    write_parquet(inc2, tmp_dir / "INCIDENCE.parquet")
    del nodes2, inc2
    import pyarrow.parquet as pq
    re_node = nc.canonical_table_sha256(pq.read_table(tmp_dir / "NODES.parquet"), NODE_COLS)
    re_inc = nc.canonical_table_sha256(pq.read_table(tmp_dir / "INCIDENCE.parquet"), INC_COLS)
    shutil.rmtree(tmp_dir)
    rebuild_identical = (re_node, re_inc) == (node_hash, inc_hash)
    if not rebuild_identical:
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BUILD_FAILED:REBUILD_MISMATCH", cohort_sha)
        return {"window_id": window_id, "status": "BUILD_FAILED:REBUILD_MISMATCH"}

    # Final outputs (rebuilt once more from source; contents proven equal above).
    out_dir.mkdir(parents=True, exist_ok=True)
    nodes, inc, facts = build_tables(window_id, cohort_ids)
    write_parquet(nodes, out_dir / "NODES.parquet")
    write_parquet(inc, out_dir / "INCIDENCE.parquet")
    final_nodes = pq.read_table(out_dir / "NODES.parquet")
    final_inc = pq.read_table(out_dir / "INCIDENCE.parquet")
    if (nc.canonical_table_sha256(final_nodes, NODE_COLS), nc.canonical_table_sha256(final_inc, INC_COLS)) != (node_hash, inc_hash):
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BUILD_FAILED:REBUILD_MISMATCH", cohort_sha)
        return {"window_id": window_id, "status": "BUILD_FAILED:REBUILD_MISMATCH"}
    qa_final = qa_checks(final_nodes, final_inc)
    if qa_final != qa or not all(v for k, v in qa.items() if k not in ("u_lt_v", "recount_check")):
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BUILD_FAILED:QA_CHECK", cohort_sha)
        return {"window_id": window_id, "status": "BUILD_FAILED:QA_CHECK", "qa": qa_final}
    node_count = final_nodes.num_rows
    inc_rows = final_inc.num_rows
    max_degree = int(final_nodes["degree"].to_numpy().max()) if node_count else 0
    count_checks = {"node_count_equals_registry": node_count == exp["node_count"],
                    "incidence_rows_equals_registry_estimate": inc_rows == exp["est_incidence_rows"]}
    if not all(count_checks.values()):
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, "BUILD_FAILED:COUNT_MISMATCH_VS_REGISTRY", cohort_sha)
        return {"window_id": window_id, "status": "BUILD_FAILED:COUNT_MISMATCH_VS_REGISTRY", **count_checks}

    outputs = []
    for name, rows, chash in (("NODES.parquet", node_count, node_hash), ("INCIDENCE.parquet", inc_rows, inc_hash)):
        p = out_dir / name
        outputs.append({"path": str(p), "sha256": nc.sha256_file(p), "bytes": p.stat().st_size,
                        "rows": rows, "canonical_content_sha256": chash})
    sem = semantic_contract()
    fp = nc.network_fingerprint(LAYER, window_id, GRAPH_TYPE, sem, cohort_sha,
                                {o["path"].rsplit("\\", 1)[-1]: o["canonical_content_sha256"] for o in outputs})
    receipt = {
        "schema": "shb-sidecar-network-receipt/1", "network_layer": LAYER, "window_id": window_id,
        "graph_type": GRAPH_TYPE, "status": "NETWORK_PASS_BUILT_SIDECAR",
        "queue_window_label": exp["queue_window_label"],
        "legacy_label_mapping": nc.LEGACY_WINDOW_LABELS if exp["queue_window_label"] != window_id else {},
        "semantic_contract": sem,
        "cohort": {k: cohort[k] for k in ("cohort_id", "fingerprint_csv", "sorted_patent_id_sha256", "patent_count",
                                          "recomputed_sorted_patent_id_sha256")} | {
            "fingerprint_csv_sha256": nc.sha256_file(nc.COHORT_FP_CSV), "cohort_ids_source": str(nc.COHORT_IDS_GZ),
            "cohort_ids_source_sha256": nc.sha256_file(nc.COHORT_IDS_GZ),
            "observed_patents_with_assignee": facts["observed_patents"],
            "cohort_patents_without_assignee": facts["cohort_patents_without_assignee"],
            "incidence_patents_subset_of_cohort": True},
        "inputs": [{"path": str(src), "sha256": src_sha, "bytes": src.stat().st_size,
                    "expected_sha256_from": str(nc.VALIDATED_INPUT_MANIFEST), "rebuild_from_raw": False}],
        "builder": {"code": [nc.source_doc(Path(__file__), "builder") | {"section": None},
                             nc.source_doc(Path(nc.__file__), "common") | {"section": None}],
                    "parameters": {"node_id_column": "assignee_id (== entity_id, checked)", "parquet_compression": "zstd",
                                   "canonical_content": "UTF-8 TSV, no header, '\\n' terminated, contract column order, floats repr"},
                    "environment": nc.environment()},
        "outputs": outputs,
        "counts": {"node_count": node_count, "edge_count": inc_rows, "isolate_count": 0, "max_degree": max_degree,
                   "arc_count": None, "incidence_rows": inc_rows,
                   "edge_count_meaning": "two-mode edges = unique patent x assignee incidence pairs"},
        "qa": qa_final | {"rebuild_identical": True, "rebuild_content_sha256": {"NODES.parquet": re_node, "INCIDENCE.parquet": re_inc},
                          **count_checks},
        "resources": {"peak_rss_bytes": nc.peak_rss_bytes(), "wall_seconds": round(time.perf_counter() - t0, 3),
                      "disk_bytes": sum(o["bytes"] for o in outputs),
                      "preflight_estimate": {"output_bytes": estimate, "free_bytes_before": free_before,
                                             "reserve_bytes": nc.DISK_RESERVE_BYTES}},
        "network_fingerprint_sha256": fp,
        "built_utc": nc.utc_now(),
    }
    if receipt["resources"]["peak_rss_bytes"] > nc.RSS_CAP_BYTES:
        nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, f"BLOCKED_RESOURCE:RSS:{receipt['resources']['peak_rss_bytes']}", cohort_sha)
        return {"window_id": window_id, "status": "BLOCKED_RESOURCE:RSS"}
    nc.atomic_write_text(receipt_path, json.dumps(receipt, ensure_ascii=False, indent=1) + "\n")
    nc.append_manifest_row({"network_layer": LAYER, "window_id": window_id, "graph_type": GRAPH_TYPE,
                            "status": "NETWORK_PASS_BUILT_SIDECAR", "receipt_path": str(receipt_path),
                            "receipt_sha256": nc.sha256_file(receipt_path), "network_fingerprint_sha256": fp,
                            "cohort_sorted_patent_id_sha256": cohort_sha, "node_count": node_count,
                            "edge_count": inc_rows, "isolate_count": 0, "max_degree": max_degree,
                            "built_utc": receipt["built_utc"], "builder_id": nc.BUILDER_ID})
    return {"window_id": window_id, "status": "NETWORK_PASS_BUILT_SIDECAR", "nodes": node_count, "incidence_rows": inc_rows,
            "peak_rss_bytes": receipt["resources"]["peak_rss_bytes"], "wall_seconds": receipt["resources"]["wall_seconds"],
            "disk_bytes": receipt["resources"]["disk_bytes"]}


def run_all() -> int:
    results = []
    for window_id in nc.WINDOWS:
        proc = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), "--window", window_id],
                              capture_output=True, text=True, cwd=str(nc.BUILDERS))
        line = (proc.stdout.strip().splitlines() or [""])[-1]
        try:
            res = json.loads(line)
        except json.JSONDecodeError:
            res = {"window_id": window_id, "status": f"BUILD_FAILED:SUBPROCESS_EXIT_{proc.returncode}",
                   "stderr_tail": proc.stderr[-800:]}
            fps = nc.load_cohort_fingerprints()
            nc.append_blocked_once(LAYER, window_id, GRAPH_TYPE, res["status"], fps[window_id]["sorted_patent_id_sha256"])
        results.append(res)
        print(json.dumps(res), flush=True)
    log = nc.NETWORKS / "logs" / f"{LAYER}_run_{time.strftime('%Y%m%dT%H%M%S')}.json"
    nc.atomic_write_text(log, json.dumps(results, indent=1) + "\n")
    return 0 if all(r["status"] in ("NETWORK_PASS_BUILT_SIDECAR", "SKIPPED_RECEIPT_VERIFIED") for r in results) else 2


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--window")
    ap.add_argument("--all", action="store_true")
    a = ap.parse_args()
    if a.all:
        return run_all()
    if a.window not in nc.WINDOWS:
        raise SystemExit(f"unknown window {a.window}")
    try:
        res = build_window(a.window)
    except Exception as exc:  # recorded as BUILD_FAILED with code, never swallowed
        code = f"BUILD_FAILED:{type(exc).__name__}:{str(exc)[:80]}"
        fps = nc.load_cohort_fingerprints()
        nc.append_blocked_once(LAYER, a.window, GRAPH_TYPE, code, fps[a.window]["sorted_patent_id_sha256"])
        res = {"window_id": a.window, "status": code}
    print(json.dumps(res), flush=True)
    return 0 if res["status"] in ("NETWORK_PASS_BUILT_SIDECAR", "SKIPPED_RECEIPT_VERIFIED") else 2


if __name__ == "__main__":
    raise SystemExit(main())
