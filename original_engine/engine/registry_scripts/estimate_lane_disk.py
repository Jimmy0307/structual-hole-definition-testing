"""Read-only disk estimate for the 432-cell assignee lane, from accepted P0/P1 per-window output sizes.

Usage: python -B estimate_lane_disk.py <offline_engineering_dir> <out_json>
"""
import json
import os
import shutil
import sys


def du(path: str) -> int:
    return sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(path) for f in fs)


def main(eng: str, out: str) -> None:
    p0 = os.path.join(eng, "p0_execution_unlock_20261207", "attempts")
    p1 = os.path.join(eng, "p1_multi_method_expansion_20261207", "attempts")
    win = {}
    for d in sorted(os.listdir(p0)):
        wid = d.replace("batch-", "")
        res = os.path.join(p0, d, "results")
        win[wid] = {"p0_nodes": os.path.getsize(os.path.join(res, "local_constraint_nodes.jsonl")),
                    "p0_dyads": os.path.getsize(os.path.join(res, "local_constraint_dyads.jsonl")),
                    "p0_attempt_total": du(os.path.join(p0, d))}
        if os.path.isdir(os.path.join(p1, wid)):
            subs = [s for s in os.listdir(os.path.join(p1, wid)) if not s.startswith("pilot")]
            ok = [s for s in subs if os.path.isfile(os.path.join(p1, wid, s, "EXECUTION_RECEIPT.json"))]
            win[wid]["p1_rsh_success_attempt"] = du(os.path.join(p1, wid, ok[-1])) if ok else 0
            win[wid]["p1_rsh_all_attempts"] = du(os.path.join(p1, wid))
    lane = [w for w in win if not w.startswith("pilot") and w != "year_2016"]
    assert len(lane) == 24, lane
    nodes = sum(win[w]["p0_nodes"] for w in lane)
    dyads = sum(win[w]["p0_dyads"] for w in lane)
    pilot = win["pilot-2016-a"]["p0_nodes"] + win["pilot-2016-a"]["p0_dyads"]
    rsh_ok = sum(win[w].get("p1_rsh_success_attempt", 0) for w in lane)
    rsh_all = sum(win[w].get("p1_rsh_all_attempts", 0) for w in lane)
    ckpt = 2  # P0/P1 executors keep a checkpoint copy equal in size to results
    node_methods, dyad_methods, edge_methods = 11, 1, 6  # bridges + 5 co-occurrence methods ~ one row per edge
    central = (node_methods * nodes + dyad_methods * (nodes + dyads) + edge_methods * dyads / 2) * ckpt + 18 * 2 * pilot * ckpt
    high = central * (rsh_all / rsh_ok if rsh_ok else 2)
    worst = central + 3 * rsh_ok * (rsh_all / rsh_ok if rsh_ok else 2)
    free = shutil.disk_usage("C:\\").free
    gb = 1e9
    res = {
        "schema": "shb-lane-disk-estimate/1",
        "lane": "assignee_projection, 18 PASS_METHOD_SPECIFIC methods x 24 windows = 432 cells (+18x2 2016 pilots)",
        "basis_bytes": {"p0_node_jsonl_24_windows": nodes, "p0_dyad_jsonl_24_windows": dyads, "p0_2016_pilot_nodes_plus_dyads": pilot,
                        "p1_rsh_successful_attempt_24_windows": rsh_ok, "p1_rsh_all_attempts_24_windows": rsh_all,
                        "p1_retry_overhead_factor": round(rsh_all / rsh_ok, 2) if rsh_ok else None,
                        "gzip_ratio_observed": {"node_jsonl": 5.1, "dyad_jsonl": 4.5, "rsh_pair_jsonl": 19.5}},
        "assumptions": "11 node-level methods ~ P0 node file; dyadic_component ~ P0 nodes+dyads; bridges + 5 co-occurrence methods ~ one row per undirected edge (~half of P0 directed dyad file); results+checkpoint copy (x2); 2016 pilot run twice per method",
        "estimate_gb": {"central_uncompressed": round(central / gb, 2), "high_with_P1_retry_overhead": round(high / gb, 2),
                        "worst_if_3_triadic_methods_emit_RSH_scale_pair_tables": round(worst / gb, 2),
                        "central_if_gzip_and_no_checkpoint_copy_kept": round(central / ckpt / 5 / gb, 2)},
        "disk_free_gb_now": round(free / gb, 2),
        "risk": ("LOW" if worst / gb < 0.5 * free / gb else "MEDIUM" if high / gb < 0.5 * free / gb else "HIGH"),
        "per_window": win,
    }
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    print(json.dumps({k: res[k] for k in ("estimate_gb", "disk_free_gb_now", "risk", "basis_bytes")}, indent=1))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
