"""Sidecar CPC network builder (NETWORK_ARTIFACT_CONTRACT_V1).

Layers: CPC_subclass_projection, CPC_group_projection (subgroup symbols), CPC_patent_incidence.
Windows: the 25 frozen ALL_UTILITY windows; annual -> rolling3 -> rolling5 -> pooled.

Usage (run from anywhere):
  python -B build_cpc_layers.py run [--layers L1,L2] [--windows W1,W2] [--rss-cap-gb 6] [--disk-reserve-gb 12]
  python -B build_cpc_layers.py verify [--layers ...] [--windows ...]
  python -B build_cpc_layers.py worker --layer L --window W     (internal; one window per process)

`run` is resumable: a window whose NETWORK_RECEIPT.json verifies (output hashes, fingerprint and
current builder code) is skipped. Each window runs in its own worker process so peak RSS is per
window; the parent kills a worker whose RSS exceeds the cap and records BLOCKED_RESOURCE.
Writes only under S\\networks\\.
"""
from __future__ import annotations

import argparse
import json
import logging
import platform
import shutil
import subprocess
import sys
import time
import traceback
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import psutil  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

from cpc_core import LEGACY_WINDOW_LABELS, all_windows, sampled_recount, window_years  # noqa: E402
from cpc_graph import build_layer, read_back  # noqa: E402
from cpc_inputs import (ARTIFACT_CONTRACT, LAYERS, DefinitionNotFrozen, InputError, cohort_sources,  # noqa: E402
                        file_record, semantic_contract, validated_rows, verified_year_files, window_cohort)
from cpc_parity import parity_2016  # noqa: E402
from cpc_receipt import (NET, PASS, RECEIPT_SCHEMA, append_manifest, blocked_row, canonical_json, code_records,  # noqa: E402
                         manifest_rows, network_fingerprint, pass_row, sha256_text, utc_now, verify_receipt,
                         write_json_atomic)

GB = 1024 ** 3
LOG_DIR = NET / "_build_log" / "cpc"
TMP_ROOT = NET / "_rebuild_tmp" / "cpc"
PARTITIONS_A, PARTITIONS_B = 16, 7
RECOUNT_SEED = 20261208
log = logging.getLogger("build_cpc_layers")


class Blocked(RuntimeError):
    """Carries a full manifest status string."""


# --------------------------------------------------------------------------- helpers

def _inside_net(path: Path) -> Path:
    path = path.resolve()
    if NET.resolve() not in path.parents:
        raise RuntimeError(f"refusing to touch path outside S\\networks: {path}")
    return path


def _retry(fn, attempts: int = 12) -> None:
    for attempt in range(attempts):
        try:
            fn()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.5 * (attempt + 1))


def _clear_dir(path: Path) -> None:
    """Empty a directory under S\networks but keep the directory itself.

    On this host an external process intermittently holds a handle on freshly used window
    directories, so rmdir fails with WinError 5 while deleting the files inside works. Window
    directories are therefore emptied in place instead of removed."""
    target = _inside_net(path)
    if not target.exists():
        return
    for child in sorted(target.iterdir(), reverse=True):
        if child.is_dir():
            _clear_dir(child)
            _try_rmdir(child)
        else:
            _retry(child.unlink)


def _try_rmdir(path: Path) -> bool:
    """Best-effort removal of an (emptied) directory; an empty leftover directory is harmless."""
    try:
        _retry(_inside_net(path).rmdir, attempts=4)
        return True
    except OSError:
        return False


def _cleanup_quietly(*paths: Path) -> list[str]:
    """Best-effort cleanup after a failure; never masks the original error, reports what remains."""
    left = []
    for p in paths:
        try:
            _clear_dir(p)
        except OSError as exc:
            left.append(f"{p.name}:{type(exc).__name__}")
    return left


def free_bytes() -> int:
    return shutil.disk_usage("C:\\").free


def estimate_output_bytes(layer: str, window: str) -> int:
    """Generous upper bound for primary + rebuild-temp outputs (uncompressed column bytes x2)."""
    row = validated_rows().get((layer, window), {})
    def num(key: str) -> int:
        try:
            return int(float(str(row.get(key, "0")).replace("<=", "").strip() or 0))
        except ValueError:
            return 0
    nodes = num("est_entities") or 250_000
    if layer == "CPC_patent_incidence":
        body = num("est_incidence_rows") * 16
    else:
        body = num("est_edges_upper") * 16
    return 2 * (body + nodes * 48)


def peak_rss() -> int:
    mi = psutil.Process().memory_info()
    return int(getattr(mi, "peak_wset", 0) or mi.rss)


def environment() -> dict:
    return {"python": platform.python_version(), "pyarrow": pa.__version__, "numpy": np.__version__,
            "psutil": psutil.__version__, "platform": platform.platform()}


def make_loader(years):
    files = {y: [Path(r["path"]) for r in verified_year_files(y)[0]] for y in years}

    def loader(year: int) -> pa.Table:
        return pa.concat_tables([pq.read_table(p, columns=["patent_id", "entity_id"]) for p in files[year]])
    return loader


# --------------------------------------------------------------------------- QA

def projection_qa(res) -> dict:
    deg, st, mem = res.degree, res.strength, res.membership
    rng = np.random.default_rng(RECOUNT_SEED)
    n = deg.size
    sample = set(rng.choice(n, size=min(48, n), replace=False).tolist()) if n else set()
    sample |= set(np.argsort(-deg, kind="stable")[:8].tolist())
    sample |= set(np.flatnonzero(deg == 0)[:4].tolist())
    sample = np.array(sorted(sample), dtype=np.int64)
    recount = sampled_recount(res.p_sorted, res.n_sorted, sample)
    mism = [int(x) for x in sample if recount[int(x)] != (int(deg[x]), int(st[x]))]
    f = res.flags
    return {"no_self_loops": f["no_self_loops"], "u_lt_v": f["u_lt_v"],
            "edges_sorted_unique": f["sorted_unique"], "shared_patent_count_ge_1": f["min_shared_patent_count_ge_1"],
            "degree_matches_edges": int(deg.sum()) == 2 * res.counts["edge_count"] and not mism,
            "strength_matches_edges": int(st.sum()) == 2 * res.stats["edge_weight_total"] and not mism,
            "membership_matches_incidence": int(mem.sum()) == res.stats["dedup_incidence_rows"],
            "recount_check": {"method": "pair-weight conservation sum(shared_patent_count)==sum_p C(s_p,2); "
                                        "independent degree/strength recount from incidence for sampled nodes "
                                        f"(seed {RECOUNT_SEED}: 48 random + 8 top-degree + up to 4 isolates)",
                              "pair_weight_conservation": f["pair_weight_conservation"],
                              "edge_weight_total": res.stats["edge_weight_total"],
                              "pair_contributions": res.stats["pair_contributions_sum_C(s,2)"],
                              "sampled_nodes": int(sample.size), "sampled_mismatches": mism}}


def incidence_qa(res) -> dict:
    mem = res.membership
    p = res.p_sorted
    unique_pairs = bool(p.size < 2 or np.all((np.diff(p.astype(np.int64)) > 0) | ((np.diff(p.astype(np.int64)) == 0) & (np.diff(res.n_sorted.astype(np.int64)) > 0))))
    return {"no_self_loops": True, "u_lt_v": None, "incidence_sorted_unique": unique_pairs,
            "degree_matches_edges": bool(np.array_equal(res.degree, mem)),
            "strength_matches_edges": bool(not res.strength.any()),
            "membership_matches_incidence": int(mem.sum()) == res.counts["incidence_rows"],
            "recount_check": {"method": "degree == membership_count == bincount(node_index) over de-duplicated incidence; "
                                        "sum(membership_count) == incidence rows",
                              "incidence_rows": res.counts["incidence_rows"], "sum_membership": int(mem.sum())}}


# --------------------------------------------------------------------------- worker

def run_worker(layer: str, window: str) -> dict:
    t0 = time.monotonic()
    graph_type = LAYERS[layer]
    out_dir = _inside_net(NET / layer / window)
    tmp_dir = _inside_net(TMP_ROOT / f"{layer}__{window}")
    est = estimate_output_bytes(layer, window)
    free0 = free_bytes()
    if free0 - est < 12 * GB:
        raise Blocked(f"BLOCKED_RESOURCE:DISK_RESERVE_12GB:free={free0},estimate={est}")
    try:
        semantic = semantic_contract(layer)
    except DefinitionNotFrozen as exc:
        raise Blocked(f"BLOCKED_DEFINITION_NOT_FROZEN:{exc}") from exc
    years = window_years(window)
    try:
        cohort_src = cohort_sources()
        year_inputs = {y: verified_year_files(y) for y in years}
        wc = window_cohort(window)
    except InputError as exc:
        raise Blocked(f"BLOCKED_INPUT:{exc}") from exc
    vrow = validated_rows().get((layer, window), {})
    if wc.recomputed_sha256 != wc.expected_sha256 or wc.recomputed_count != wc.expected_count \
            or (vrow and vrow.get("cohort_fingerprint_sha256") != wc.expected_sha256):
        raise Blocked("BUILD_FAILED:COHORT_FINGERPRINT_MISMATCH")
    loader = make_loader(years)
    _clear_dir(out_dir); _clear_dir(tmp_dir)
    log.info("build A %s %s", layer, window)
    res = build_layer(layer, years, loader, wc.patent_ids, out_dir, PARTITIONS_A, keep_incidence=True)
    for name, o in res.outputs.items():
        rb, rows = read_back(Path(o["path"]))
        if rb != o["canonical_content_sha256"] or rows != o["rows"]:
            raise Blocked(f"BUILD_FAILED:READBACK_MISMATCH:{name}")
    qa = projection_qa(res) if graph_type != "two_mode" else incidence_qa(res)
    p_n_dropped = (res.p_sorted, res.n_sorted)
    res.p_sorted = res.n_sorted = None
    del p_n_dropped
    if free_bytes() - est / 2 < 12 * GB:
        raise Blocked(f"BLOCKED_RESOURCE:DISK_RESERVE_12GB:free={free_bytes()},estimate_rebuild={est // 2}")
    log.info("build B (rebuild, %d partitions) %s %s", PARTITIONS_B, layer, window)
    reb = build_layer(layer, years, loader, wc.patent_ids, tmp_dir, PARTITIONS_B, keep_incidence=False)
    rebuild_hashes = {k: v["canonical_content_sha256"] for k, v in reb.outputs.items()}
    primary_hashes = {k: v["canonical_content_sha256"] for k, v in res.outputs.items()}
    _clear_dir(tmp_dir)
    _try_rmdir(tmp_dir)
    if rebuild_hashes != primary_hashes or reb.counts != res.counts:
        raise Blocked("BUILD_FAILED:REBUILD_MISMATCH")
    qa["rebuild_identical"] = True
    qa["rebuild_content_sha256"] = sha256_text(canonical_json(rebuild_hashes))
    qa["rebuild_method"] = f"independent second build into deleted temp folder with {PARTITIONS_B} merge partitions (primary {PARTITIONS_A})"
    if window == "year_2016":
        qa["parity_2016"] = parity_2016(layer, out_dir)
        if qa["parity_2016"]["status"] != "PARITY_PASS_EXACT":
            raise Blocked("BUILD_FAILED:PARITY_MISMATCH_2016")
    failed = [k for k, v in qa.items() if v is False]
    if failed:
        raise Blocked(f"BUILD_FAILED:QA_FAIL:{'|'.join(failed)}")
    return _finish_receipt(layer, window, graph_type, semantic, wc, cohort_src, year_inputs, res, qa,
                           {"est": est, "free0": free0, "t0": t0, "out_dir": out_dir})


def _finish_receipt(layer, window, graph_type, semantic, wc, cohort_src, year_inputs, res, qa, ctx) -> dict:
    outputs = []
    for name in sorted(res.outputs):
        o = res.outputs[name]
        rec = file_record(Path(o["path"]))
        outputs.append({**rec, "rows": o["rows"], "canonical_content_sha256": o["canonical_content_sha256"]})
    fp, sem_sha = network_fingerprint(layer, window, graph_type, semantic, wc.expected_sha256, outputs)
    inputs = [cohort_src["membership"], cohort_src["fingerprint_csv"], cohort_src["fingerprint_receipt"]]
    for y in sorted(year_inputs):
        files, receipt_rec, _ = year_inputs[y]
        inputs.append({**receipt_rec, "role": f"CPC_CURRENT year={y} integrity receipt"})
        inputs.extend(files)
    patents_without = wc.recomputed_count - res.stats["patents_with_incidence"]
    receipt = {
        "schema": RECEIPT_SCHEMA, "network_layer": layer, "window_id": window, "graph_type": graph_type,
        "status": PASS, "built_utc": utc_now(),
        "window_aliases": {k: v for k, v in LEGACY_WINDOW_LABELS.items() if v == window},
        "semantic_contract": semantic, "semantic_contract_sha256": sem_sha,
        "cohort": {"cohort_id": "ALL_UTILITY", "fingerprint_csv": cohort_src["fingerprint_csv"]["path"],
                   "fingerprint_csv_sha256": cohort_src["fingerprint_csv"]["sha256"],
                   "sorted_patent_id_sha256": wc.expected_sha256, "patent_count": wc.expected_count,
                   "recomputed_sorted_patent_id_sha256": wc.recomputed_sha256, "recomputed_patent_count": wc.recomputed_count,
                   "recomputed_from": "membership file rows with grant_year in window years, sorted, len-prefixed sha256 (build_window_fingerprints.py digest)",
                   "years": list(wc.years), "patents_with_cpc_incidence": res.stats["patents_with_incidence"],
                   "cohort_patents_without_current_cpc": patents_without,
                   "missing_cpc_policy": "cohort patents without a current CPC row stay in the window patent set but contribute no incidence rows or nodes (frozen CPC_join: 26 utility grants have no current CPC; not imputed)"},
        "inputs": inputs,
        "builder": {"code": code_records(), "parameters": {"partitions_primary": PARTITIONS_A, "partitions_rebuild": PARTITIONS_B,
                    "recount_seed": RECOUNT_SEED, "rss_cap_bytes": 6 * GB, "disk_reserve_bytes": 12 * GB,
                    "artifact_contract": file_record(ARTIFACT_CONTRACT),
                    "canonical_content_spec": "UTF-8 TSV: header line of column names; one line per row in file sort order; '\\t' separator; '\\n' terminator; ints decimal; strings verbatim"},
                    "environment": environment()},
        "outputs": outputs,
        "counts": res.counts,
        "incidence_stats": res.stats,
        "qa": qa,
        "resources": {"peak_rss_bytes": peak_rss(), "peak_rss_source": "psutil peak_wset of the worker process (build + rebuild + QA)",
                      "wall_seconds": round(time.monotonic() - ctx["t0"], 3), "disk_bytes": sum(o["bytes"] for o in outputs),
                      "preflight_estimate": {"estimated_output_bytes_with_rebuild_temp": ctx["est"], "free_bytes_before": ctx["free0"],
                                             "disk_reserve_bytes": 12 * GB, "free_bytes_after": free_bytes()}},
        "network_fingerprint_sha256": fp,
    }
    write_json_atomic(ctx["out_dir"] / "NETWORK_RECEIPT.json", receipt)
    return receipt


def worker_main(layer: str, window: str) -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    result_path = LOG_DIR / f"{layer}__{window}.result.json"
    try:
        rec = run_worker(layer, window)
        result = {"status": PASS, "peak_rss_bytes": rec["resources"]["peak_rss_bytes"]}
        code = 0
    except Blocked as exc:
        result = {"status": str(exc), "peak_rss_bytes": peak_rss()}
        code = 3
    except MemoryError:
        result = {"status": f"BLOCKED_RESOURCE:RSS:MemoryError:peak_wset={peak_rss()}", "peak_rss_bytes": peak_rss()}
        code = 3
    except Exception as exc:  # noqa: BLE001 - recorded with traceback, never swallowed
        result = {"status": f"BUILD_FAILED:EXCEPTION:{type(exc).__name__}", "error": str(exc)[:500],
                  "traceback": traceback.format_exc()[-4000:], "peak_rss_bytes": peak_rss()}
        code = 4
    write_json_atomic(result_path, {**result, "network_layer": layer, "window_id": window, "utc": utc_now()})
    if code:
        left = _cleanup_quietly(NET / layer / window, TMP_ROOT / f"{layer}__{window}")
        if left:
            write_json_atomic(result_path, {**result, "network_layer": layer, "window_id": window, "utc": utc_now(),
                                            "cleanup_left_behind": left})
    return code


# --------------------------------------------------------------------------- orchestrator

def _latest_row(layer: str, window: str) -> dict | None:
    rows = [r for r in manifest_rows() if r["network_layer"] == layer and r["window_id"] == window]
    return rows[-1] if rows else None


def _run_child(layer: str, window: str, cap: int) -> tuple[str, int, float]:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    result_path = LOG_DIR / f"{layer}__{window}.result.json"
    if result_path.exists():
        result_path.unlink()
    cmd = [sys.executable, "-B", str(Path(__file__).resolve()), "worker", "--layer", layer, "--window", window]
    t0 = time.monotonic()
    with (LOG_DIR / f"{layer}__{window}.log").open("a", encoding="utf-8") as lf:
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT)
        ps = psutil.Process(proc.pid)
        sampled = 0
        while proc.poll() is None:
            try:
                rss = ps.memory_info().rss
            except psutil.Error:
                rss = 0
            sampled = max(sampled, rss)
            if rss > cap:
                proc.kill(); proc.wait()
                _cleanup_quietly(NET / layer / window, TMP_ROOT / f"{layer}__{window}")
                return f"BLOCKED_RESOURCE:RSS:measured={rss},cap={cap}", sampled, time.monotonic() - t0
            time.sleep(0.2)
    if not result_path.exists():
        return f"BUILD_FAILED:WORKER_EXIT_{proc.returncode}", sampled, time.monotonic() - t0
    result = json.loads(result_path.read_text(encoding="utf-8"))
    return result["status"], max(sampled, int(result.get("peak_rss_bytes") or 0)), time.monotonic() - t0


def orchestrate(layers: list[str], windows: list[str], cap: int, reserve: int) -> list[dict]:
    summary = []
    code = code_records()
    for layer in layers:
        for window in windows:
            wdir = NET / layer / window
            ok, reason, rec = verify_receipt(wdir, layer, window, code)
            if ok:
                row = pass_row(rec, wdir / "NETWORK_RECEIPT.json")
                latest = _latest_row(layer, window)
                if not latest or latest["status"] != PASS or latest["receipt_sha256"] != row["receipt_sha256"]:
                    append_manifest(row)
                log.info("SKIP verified %s %s", layer, window)
                summary.append({"layer": layer, "window": window, "status": PASS, "skipped": True})
                continue
            est = estimate_output_bytes(layer, window)
            free = free_bytes()
            if free - est < reserve:
                status = f"BLOCKED_RESOURCE:DISK_RESERVE_12GB:free={free},estimate={est}"
                append_manifest(blocked_row(layer, window, LAYERS[layer], status))
                summary.append({"layer": layer, "window": window, "status": status})
                continue
            log.info("BUILD %s %s (free=%.1f GB, est=%.2f GB, prior=%s)", layer, window, free / GB, est / GB, reason)
            status, peak, wall = _run_child(layer, window, cap)
            if status == PASS:
                ok, reason, rec = verify_receipt(wdir, layer, window, code)
                status = PASS if ok else f"BUILD_FAILED:RECEIPT_VERIFY:{reason}"
            if status == PASS:
                append_manifest(pass_row(rec, wdir / "NETWORK_RECEIPT.json"))
                c = rec["counts"]
                log.info("PASS %s %s nodes=%d edges=%d peak=%.2fGB wall=%.0fs", layer, window, c["node_count"], c["edge_count"], peak / GB, wall)
            else:
                append_manifest(blocked_row(layer, window, LAYERS[layer], status))
                log.warning("NOT PASS %s %s: %s", layer, window, status)
            summary.append({"layer": layer, "window": window, "status": status, "peak_rss_bytes": peak, "wall_seconds": round(wall, 1)})
    return summary


def verify_only(layers: list[str], windows: list[str]) -> list[dict]:
    code = code_records()
    out = []
    for layer in layers:
        for window in windows:
            ok, reason, _ = verify_receipt(NET / layer / window, layer, window, code)
            out.append({"layer": layer, "window": window, "verified": ok, "reason": reason})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--layers", default=",".join(LAYERS))
        p.add_argument("--windows", default=",".join(all_windows()))
        p.add_argument("--rss-cap-gb", type=float, default=6.0)
        p.add_argument("--disk-reserve-gb", type=float, default=12.0)
    w = sub.add_parser("worker")
    w.add_argument("--layer", required=True, choices=list(LAYERS))
    w.add_argument("--window", required=True)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    if args.cmd == "worker":
        return worker_main(args.layer, LEGACY_WINDOW_LABELS.get(args.window, args.window))
    layers = [x for x in args.layers.split(",") if x]
    windows = [LEGACY_WINDOW_LABELS.get(x, x) for x in args.windows.split(",") if x]
    bad = [x for x in layers if x not in LAYERS] + [x for x in windows if x not in all_windows()]
    if bad:
        ap.error(f"unknown layer/window: {bad}")
    windows = [x for x in all_windows() if x in windows]   # enforce annual -> rolling3 -> rolling5 -> pooled
    if args.cmd == "verify":
        res = verify_only(layers, windows)
    else:
        res = orchestrate(layers, windows, int(args.rss_cap_gb * GB), int(args.disk_reserve_gb * GB))
    sys.stdout.write(json.dumps(res, indent=1) + "\n")
    return 0 if all(r.get("status", PASS) == PASS and r.get("verified", True) for r in res) else 2


if __name__ == "__main__":
    raise SystemExit(main())
