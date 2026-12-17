"""Accept one executed plugin cell (write-once), generalised from P1 accept_rsh_batch_v3c.

A cell is accepted only if: its manifest binding hash holds; every input/code hash re-verifies; the resource
preflight and pre-run receipts re-verify; each declared run has a PASS execution receipt bound to this exact
manifest with re-verified output hashes and an oracle PASS. Pilot cells (method's pilot window) need two
independent runs with identical output SHA-256 values; production cells need an accepted pilot for the same plugin
and parameter hashes. Accepted records live only under S\\accepted and are never overwritten; P0/P1 accepted
results (50 accepted + 275 reuse) are never touched or recounted.

Usage: python -B accept_cells.py --manifest <CELL_MANIFEST.json> [--config cfg.json]
Exit:  0 accepted (or already accepted identically), 2 oracle not PASS, 3 gate fail, 5 transient I/O.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shb_io import (  # noqa: E402
    EXIT_PASS, GateFail, OracleFail, ResourceExceeded, classify_exception, copy_once, emit, install_offline_guard, read_json,
    read_recorded_json, require_free_disk, sha256_file, utc_now, verify_records, write_once_json,
)

install_offline_guard()

import shb_bindings as bind  # noqa: E402
import shb_cells as cells  # noqa: E402
from shb_config import ensure_under_root, load_config, root  # noqa: E402
from shb_prune import prune_accepted_cell  # noqa: E402

OUTPUT_KINDS = ("rows_jsonl_gz", "result_parquet")
COPY_NAMES = {"rows_jsonl_gz": "RESULT_ROWS.jsonl.gz", "result_parquet": "RESULT.parquet"}


def _gz_content_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with gzip.open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _execution(root_dir: Path, manifest: dict[str, Any], manifest_sha: str, run_id: str, cfg: dict[str, Any]) -> dict[str, Any]:
    path = cells.attempt_dir(root_dir, cells.group_of(manifest), manifest["window_id"], run_id) / cells.EXEC_RECEIPT_NAME
    if not path.is_file():
        raise GateFail("EXECUTION_RECEIPT_MISSING", run_id)
    receipt = read_json(path)
    if receipt.get("status") != "PASS_PLUGIN_CELL_EXECUTION":
        raise GateFail("EXECUTION_NOT_PASS", run_id)
    if (
        receipt.get("manifest_sha256") != manifest_sha
        or receipt.get("binding_sha256") != manifest["binding_sha256"]
        or receipt.get("run_id") != run_id
        or receipt.get("plugin_sha256") != manifest["plugin"]["sha256"]
    ):
        raise GateFail("EXECUTION_BINDING_MISMATCH", run_id)
    if (
        receipt.get("network_fingerprint_sha256") != manifest["network_fingerprint_sha256"]
        or receipt.get("cohort_fingerprint_sha256") != manifest["cohort_fingerprint_sha256"]
    ):
        raise GateFail("EXECUTION_FINGERPRINT_MISMATCH", run_id)
    if receipt.get("oracle", {}).get("status") != "PASS":
        raise OracleFail("ORACLE_NOT_PASS_IN_RECEIPT", run_id)
    _check_recorded_usage(manifest, receipt, run_id, cfg)
    verify_records(receipt["output_hashes"], "OUTPUT")
    kinds = {o["kind"]: o for o in receipt["output_hashes"]}
    if set(kinds) != set(OUTPUT_KINDS):
        raise GateFail("OUTPUT_KINDS_MISMATCH", run_id)
    gz = kinds["rows_jsonl_gz"]
    if _gz_content_sha256(Path(gz["path"])) != gz["canonical_content_sha256"]:
        raise GateFail("OUTPUT_CANONICAL_CONTENT_SHA256_MISMATCH", run_id)
    if kinds["result_parquet"]["canonical_content_sha256"] != gz["canonical_content_sha256"]:
        raise GateFail("OUTPUT_PARQUET_CONTENT_BINDING_MISMATCH", run_id)
    report = receipt.get("oracle_report") or {}
    verify_records([report] if report else [], "ORACLE_REPORT")
    return {
        "run_id": run_id,
        "receipt_path": str(path),
        "receipt_sha256": sha256_file(path),
        "output_hashes": receipt["output_hashes"],
        "row_count": receipt["row_count"],
        "oracle": receipt["oracle"],
        "oracle_report": receipt.get("oracle_report"),
        "timings": receipt["timings"],
        "resource_usage": receipt["resource_usage"],
        "attached_domain_inputs": receipt.get("attached_domain_inputs", []),
    }


def _check_recorded_usage(manifest: dict[str, Any], receipt: dict[str, Any], run_id: str, cfg: dict[str, Any]) -> None:
    """Defence in depth: recorded peak RSS / wall / CPU must be within the manifest's limits (exit 4, never retried).

    Tier cells (P4) are checked against their validated effective limits (only the RSS cap differs)."""
    limits = cells.effective_limits(cfg, manifest)
    peak = (receipt.get("resource_usage") or {}).get("peak_rss_bytes")
    wall = (receipt.get("timings") or {}).get("wall_seconds")
    cpu = (receipt.get("timings") or {}).get("cpu_seconds")
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (peak, wall, cpu)):
        raise GateFail("EXECUTION_RESOURCE_USAGE_NOT_RECORDED", run_id)
    if peak > int(limits["max_rss_bytes"]) or wall > float(limits["max_wall_seconds"]) or cpu > float(limits["max_cpu_seconds"]):
        raise ResourceExceeded("RECORDED_RESOURCE_USAGE_ABOVE_MANIFEST_LIMITS",
                               f"{run_id}: peak_rss={peak} wall={wall:.1f} cpu={cpu:.1f} limits={limits}")


def _verify_manifest_evidence(cfg: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    if any(manifest.get("gates", {}).get(g) != "PASS" for g in cells.REQUIRED_GATES):
        raise GateFail("MANIFEST_GATE_NOT_PASS")
    bind.verify_method_gate(cfg, manifest)  # registry, or (sidecar lane) the same P3 addendum row + evidence
    inputs = verify_records(manifest["input_hashes"], "INPUT")
    code = verify_records(manifest["code_hashes"], "CODE")
    verify_records(manifest.get("attached_domain_inputs", []), "ATTACHED_DOMAIN_INPUT")
    preflight = read_recorded_json(manifest["resource_preflight"]["path"], manifest["resource_preflight"]["sha256"], "RESOURCE_PREFLIGHT")
    pre_run = read_recorded_json(manifest["pre_run_contract"]["path"], manifest["pre_run_contract"]["sha256"], "PRE_RUN_CONTRACT")
    if preflight.get("status") != "PASS_BOUNDED_RESOURCE_PREFLIGHT" or pre_run.get("status") != "PASS_PRE_RUN_CONTRACT":
        raise GateFail("PREFLIGHT_OR_PRE_RUN_NOT_PASS")
    qb = manifest["queue_binding"]
    queue_rows, queue_sha = bind.load_queue(cfg)
    if queue_sha != qb["source_queue_sha256"]:
        raise GateFail("QUEUE_CHANGED_SINCE_PREPARE")
    if qb["queue_row_present"]:
        matches = [r for r in queue_rows if r.get(bind.QUEUE_ID_FIELD) == qb["queue_cell_id"]]
        if len(matches) != 1:
            raise GateFail("SOURCE_QUEUE_ROW_NOT_UNIQUE", qb["queue_cell_id"])
        bind.verify_lane_row(cfg, matches[0], manifest["method_id"], manifest["window_id"], manifest.get("lane_id"),
                             cells.layer_of(manifest))
    if bind.is_sidecar(bind.lane_by_id(cfg, manifest.get("lane_id"))):
        # supersession (latest PASS row), receipt + outputs, cohort binding: never accept against a replaced network
        bind.verify_window_context(cfg, manifest, matches[0] if qb["queue_row_present"] else None)
    return {"verified_input_files": len(inputs), "verified_code_files": len(code)}


def _copy_outputs(cfg: dict[str, Any], execution: dict[str, Any], target_dir: Path) -> list[dict[str, Any]]:
    copies = []
    for output in execution["output_hashes"]:
        target = ensure_under_root(cfg, target_dir / COPY_NAMES[output["kind"]])
        sha = copy_once(Path(output["path"]), target)
        if sha != output["sha256"]:
            raise GateFail("ACCEPTED_COPY_HASH_MISMATCH", output["kind"])
        copies.append({"kind": output["kind"], "path": str(target), "bytes": target.stat().st_size, "sha256": sha,
                       "canonical_content_sha256": output["canonical_content_sha256"], "rows": output["rows"]})
    report = execution.get("oracle_report")
    if report:
        target = ensure_under_root(cfg, target_dir / "ORACLE_REPORT.json")
        sha = copy_once(Path(report["path"]), target)
        copies.append({"kind": "oracle_report", "path": str(target), "bytes": target.stat().st_size, "sha256": sha})
    return copies


def _existing_matches(path: Path, outputs: list[dict[str, Any]]) -> bool:
    existing = read_json(path)
    recorded = {o["kind"]: o["sha256"] for o in existing.get("accepted_outputs", []) if o["kind"] in OUTPUT_KINDS}
    return recorded == {o["kind"]: o["sha256"] for o in outputs if o["kind"] in OUTPUT_KINDS}


def accept(cfg: dict[str, Any], manifest_path: Path) -> dict[str, Any]:
    root_dir = root(cfg)
    manifest_sha = sha256_file(manifest_path)
    manifest = cells.load_manifest(manifest_path)
    evidence = _verify_manifest_evidence(cfg, manifest)
    run_ids = manifest["run_ids"]
    if run_ids != cells.run_ids_for(manifest["cell_kind"], manifest["manifest_version"]):
        raise GateFail("RUN_IDS_NOT_CANONICAL")
    executions = [_execution(root_dir, manifest, manifest_sha, rid, cfg) for rid in run_ids]
    hashes = [{o["kind"]: (o["sha256"], o["canonical_content_sha256"]) for o in e["output_hashes"]} for e in executions]
    is_pilot = manifest["cell_kind"] == cells.KIND_PILOT
    if is_pilot:
        if len(executions) != 2 or executions[0]["run_id"] == executions[1]["run_id"]:
            raise GateFail("PILOT_REQUIRES_TWO_INDEPENDENT_RUNS")
        if hashes[0] != hashes[1]:
            raise GateFail("PILOT_REPRODUCIBILITY_HASH_MISMATCH", repr(hashes))
        reproducibility = {"independent_runs": 2, "outputs_identical": True, "status": "PASS_IDENTICAL_OUTPUT_HASHES"}
        pilot_record_path = None
    else:
        if not manifest["queue_binding"]["queue_row_present"]:
            raise GateFail("PRODUCTION_CELL_WITHOUT_QUEUE_ROW")
        pilot_manifest = cells.latest_pilot_manifest(root_dir, cells.group_of(manifest),
                                                     cells.pilot_window_of(manifest, cfg["pilot_window"]))
        pilot_record_path = cells.pilot_accepted(root_dir, manifest, pilot_manifest) if pilot_manifest else None
        if pilot_record_path is None:
            raise GateFail("PILOT_NOT_ACCEPTED_FOR_PLUGIN_AND_PARAMETERS")
        reproducibility = {"independent_runs": 1, "outputs_identical": None, "status": "PASS_SINGLE_EXECUTION_AFTER_ACCEPTED_PILOT"}
    primary = executions[-1]
    base = {
        "accepted_utc": utc_now(),
        "method_id": manifest["method_id"],
        "window_id": manifest["window_id"],
        "cell_kind": manifest["cell_kind"],
        "cell_group": cells.group_of(manifest),
        "network_layer": cells.layer_of(manifest),
        "lane_id": manifest.get("lane_id") or bind.DEFAULT_LANE_ID,
        "pilot_selection": manifest.get("pilot_selection"),
        "queue_cell_id": manifest["queue_binding"].get("queue_cell_id"),
        "plugin": manifest["plugin"],
        "plugin_sha256": manifest["plugin"]["sha256"],
        "parameters": manifest["parameters"],
        "parameter_sha256": manifest["parameter_sha256"],
        "unit_level": manifest["unit_level"],
        "source": manifest["source"],
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha,
        "binding_sha256": manifest["binding_sha256"],
        "network_fingerprint_sha256": manifest["network_fingerprint_sha256"],
        "cohort_fingerprint_sha256": manifest["cohort_fingerprint_sha256"],
        "queue_binding": manifest["queue_binding"],
        "registry_binding": manifest["registry_binding"],
        "release": manifest["release"],
        "cohort_binding": manifest["cohort_binding"],
        "network_binding": manifest["network_binding"],
        "resource_preflight": manifest["resource_preflight"],
        "pre_run_contract": manifest["pre_run_contract"],
        "hash_reverification": {**evidence, "status": "PASS"},
        "attached_domain_inputs": manifest.get("attached_domain_inputs", []),
        "row_count": primary["row_count"],
        "oracle": primary["oracle"],
        "executions": executions,
        "reproducibility": reproducibility,
        "production_graph": bool(manifest["production_graph"]),
        "synthetic_data_used": not bool(manifest["production_graph"]),
        "counted_in_p0_p1_totals": False,
        "reuse_of_historical_275": False,
    }
    per_copy = sum(Path(o["path"]).stat().st_size for o in primary["output_hashes"])
    if primary.get("oracle_report"):
        per_copy += Path(primary["oracle_report"]["path"]).stat().st_size
    targets = int(is_pilot) + int(not is_pilot or manifest["queue_binding"]["queue_row_present"])
    require_free_disk(root_dir, per_copy * targets, int(cfg["disk_reserve_bytes"]), "accept copies")  # pause, retried
    written = []
    if is_pilot:
        pilot_dir = ensure_under_root(cfg, cells.pilot_accept_dir(root_dir, cells.group_of(manifest), manifest))
        copies = _copy_outputs(cfg, primary, pilot_dir)
        path = pilot_dir / cells.PILOT_ACCEPTED_NAME
        if path.is_file():
            if not _existing_matches(path, copies):
                raise GateFail("IMMUTABLE_PILOT_ACCEPTANCE_CONFLICT", str(path))
        else:
            write_once_json(path, {"schema": "shb-offline-pilot-acceptance/1", "status": "ACCEPTED_PILOT_REPRODUCIBILITY",
                                   **base, **cells.pilot_key(manifest),
                                   "attached_domain_inputs_sha256": cells.attached_inputs_sha256(manifest),
                                   "accepted_outputs": copies})
            written.append(str(path))
        pilot_record_path = path
    # A pilot without a queue row is pilot-only. A pilot WITH a queue row (sidecar lane: the legacy "2016" rows map to
    # year_2016) is also that row's production result, accepted on the stronger twice-run reproducibility evidence.
    production_path = cells.accepted_cell_dir(root_dir, cells.group_of(manifest), manifest["window_id"]) / cells.ACCEPTED_NAME
    if is_pilot and production_path.is_file():
        pass  # an accepted queue row is never re-accepted: a re-run pilot only adds its PILOT_ACCEPTANCE
    elif not is_pilot or manifest["queue_binding"]["queue_row_present"]:
        cell_dir = ensure_under_root(cfg, cells.accepted_cell_dir(root_dir, cells.group_of(manifest), manifest["window_id"]))
        copies = _copy_outputs(cfg, primary, cell_dir)
        path = cell_dir / cells.ACCEPTED_NAME
        if path.is_file():
            if not _existing_matches(path, copies):
                raise GateFail("IMMUTABLE_ACCEPTED_RESULT_CONFLICT", str(path))
        else:
            write_once_json(path, {
                "schema": "shb-offline-accepted-production-result/1", "status": "ACCEPTED_PRODUCTION_RESULT", **base,
                "pilot_acceptance": {"path": str(pilot_record_path), "sha256": sha256_file(pilot_record_path)},
                "accepted_outputs": copies,
            })
            written.append(str(path))
    pruned = prune_accepted_cell(cfg, cells.group_of(manifest), manifest["window_id"])
    return {"status": "ACCEPTED" if written else "ALREADY_ACCEPTED", "written": written, "checkpoint_bytes_pruned": pruned,
            "method_id": manifest["method_id"], "cell_group": cells.group_of(manifest), "window_id": manifest["window_id"],
            "cell_kind": manifest["cell_kind"], "queue_cell_id": manifest["queue_binding"].get("queue_cell_id")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Accept one executed plugin cell (write-once).")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--config")
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        result = accept(cfg, Path(args.manifest))
        emit(result)
        return EXIT_PASS
    except Exception as exc:  # noqa: BLE001
        code, status, reason = classify_exception(exc)
        emit({"status": status, "code": reason, "message": str(exc)[:2000], "traceback": traceback.format_exc()[-3000:]})
        return code


if __name__ == "__main__":
    raise SystemExit(main())
