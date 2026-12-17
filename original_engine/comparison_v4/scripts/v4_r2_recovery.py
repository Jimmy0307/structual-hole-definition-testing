"""One-shot, allowlisted recovery and evidence rebuild for the five R1 failures."""
from __future__ import annotations

import csv
import json
import math
import shutil
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import v4_pipeline as p


RECOVERY_SPECS = {
    "facd583faf65d1a98ed8": ("assignee_projection", "year_2016"),
    "9c394c0f6fe8bf30aec6": ("assignee_projection", "year_2019"),
    "e4dd938c12cb580aca50": ("assignee_projection", "pooled_2016_2025"),
    "f3cb080ff32e7ce0deb2": ("citation_directed", "rolling3_2019_2021"),
    "1a61e78e03056922fece": ("citation_directed", "rolling3_2023_2025"),
}
R1 = p.V4.parent / "v4_20261214_r1"
RECOVERY = p.V4 / "recovery"
LEDGER_PATH = RECOVERY / "V4_R2_ATTEMPT_LEDGER.json"
RECEIPTS_PATH = RECOVERY / "V4_R2_UNIT_RECOVERY_RECEIPTS.json"


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(path: Path, payload: dict[str, Any]) -> None:
    p.write_json(path, payload)


def _bind_and_verify_r1() -> dict[str, Any]:
    status_path = R1 / "RUNNER_STATUS.json"
    manifest_path = R1 / "V4_OUTPUT_MANIFEST.csv"
    failure_path = R1 / "V4_UNIT_FAILURES.csv"
    status = json.loads(status_path.read_text(encoding="utf-8"))
    if status.get("state") != "COMPLETED_PARTIAL":
        raise RuntimeError("R1 runner is not in the expected terminal partial state")
    run = status.get("result", {}).get("run", {})
    if (run.get("analysis_units"), run.get("units_completed"), run.get("units_blocked")) != (108, 103, 5):
        raise RuntimeError("R1 analysis-unit counts differ from the frozen recovery baseline")
    manifest_rows = p.read_csv(manifest_path)
    manifest_sha = p.sha256(manifest_path)
    if len(manifest_rows) != 570 or manifest_sha != status.get("output_manifest_sha256"):
        raise RuntimeError("R1 output manifest count/hash differs from its terminal receipt")
    mismatches = []
    for row in manifest_rows:
        target = R1 / row["path"]
        if (not target.is_file() or target.stat().st_size != int(row["bytes"])
                or p.sha256(target) != row["sha256"]):
            mismatches.append(row["path"])
    if mismatches:
        raise RuntimeError(f"R1 output manifest verification failed: {mismatches[:5]}")
    failure_rows = p.read_csv(failure_path)
    if {row["unit_id"] for row in failure_rows} != set(RECOVERY_SPECS):
        raise RuntimeError("R1 failure set does not match the five authorized recovery units")

    checkpoint_hashes = {}
    for unit_id in sorted(RECOVERY_SPECS):
        source = R1 / "results" / "units" / f"unit_{unit_id}" / "CHECKPOINT.json"
        target = p.V4 / "results" / "units" / f"unit_{unit_id}" / "CHECKPOINT.json"
        source_doc = json.loads(source.read_text(encoding="utf-8"))
        if source_doc.get("status") != "BLOCKED":
            raise RuntimeError(f"R1 unit {unit_id} is not BLOCKED")
        source_sha, target_sha = p.sha256(source), p.sha256(target)
        if source_sha != target_sha:
            raise RuntimeError(f"R2 carried-forward checkpoint differs from R1 for {unit_id}")
        checkpoint_hashes[unit_id] = source_sha

    result = {
        "schema": "shb-v4-r2-baseline-binding/1", "status": "PASS", "verified_utc": _utc(),
        "r1_status_sha256": p.sha256(status_path), "r1_output_manifest_sha256": manifest_sha,
        "r1_failure_csv_sha256": p.sha256(failure_path), "r1_output_manifest_rows": len(manifest_rows),
        "r1_manifest_mismatches": 0, "r1_analysis_units": 108, "r1_pass_units": 103,
        "r1_blocked_units": 5, "r1_checkpoint_sha256": checkpoint_hashes,
        "p4_queue_sha256": run.get("effective_queue_sha256") or status.get("result", {}).get("p0", {}).get("queue_sha256"),
        "protected_source": "R1 is read-only; R2 is the only recovery write target",
    }
    _write(RECOVERY / "V4_R2_BASELINE_BINDING.json", result)
    return result


def _collect_recovery_groups(records: list[dict[str, Any]]) -> dict[tuple[str, str, str], list[dict[str, Any]]]:
    eligible = [r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"
                and r.get("analysis_eligibility") == "PASS" and r.get("grain") == "node"
                and r.get("score_direction") in {"DIRECT", "INVERSE"}
                and r.get("network_fingerprint_sha256") and r.get("cohort_fingerprint_sha256")]
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for record in eligible:
        key = (record["canonical_layer"], record["window_id"], record["cohort_fingerprint_sha256"])
        groups[key].append(record)
    return groups


def _recover_only_allowlisted(records: list[dict[str, Any]], preflight: dict[str, Any]) -> list[dict[str, Any]]:
    if preflight.get("status") != "PASS":
        raise RuntimeError("R2 recovery requires a passing current preflight")
    if LEDGER_PATH.exists() or RECEIPTS_PATH.exists():
        raise RuntimeError("R2 one-shot recovery ledger already exists; refusing to retry any unit")
    groups = _collect_recovery_groups(records)
    baseline = json.loads((RECOVERY / "V4_R2_BASELINE_BINDING.json").read_text(encoding="utf-8"))
    expected_cp_hashes = baseline["r1_checkpoint_sha256"]
    _, _, _, relations = p._mapping_tables()
    receipts: list[dict[str, Any]] = []
    ledger = {"schema": "shb-v4-r2-one-shot-ledger/1", "started_utc": _utc(), "attempts": []}

    for unit_id, (expected_layer, expected_window) in RECOVERY_SPECS.items():
        matches = [(key, grouped) for key, grouped in groups.items()
                   if key[0] == expected_layer and key[1] == expected_window and p._unit_id(key) == unit_id]
        if len(matches) != 1:
            raise RuntimeError(f"allowlisted R1 unit does not map uniquely to current verified inputs: {unit_id}")
        key, unit_records = matches[0]
        unit_dir = p.V4 / "results" / "units" / f"unit_{unit_id}"
        checkpoint_path = unit_dir / "CHECKPOINT.json"
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        input_digest = p._unit_input_digest(key, unit_records)
        if checkpoint.get("status") != "BLOCKED" or checkpoint.get("attempt_count") != 1:
            raise RuntimeError(f"unit is not at its single permitted R1 failure state: {unit_id}")
        if checkpoint.get("unit_input_sha256") != input_digest:
            raise RuntimeError(f"unit input hash changed since R1: {unit_id}")
        r1_cp = R1 / "results" / "units" / f"unit_{unit_id}" / "CHECKPOINT.json"
        if p.sha256(r1_cp) != expected_cp_hashes[unit_id]:
            raise RuntimeError(f"R1 checkpoint changed since baseline binding: {unit_id}")

        gate_ok, gate_state = p._wait_start_gate(timeout_seconds=0)
        if not gate_ok:
            raise RuntimeError(f"bounded recovery gate failed before {unit_id}: {gate_state}")

        partial_dir = RECOVERY / "r1_partial_output_archive" / f"unit_{unit_id}"
        partial_hashes = {}
        for filename in p.OUTPUT_KINDS.values():
            old_output = unit_dir / filename
            if old_output.is_file():
                partial_dir.mkdir(parents=True, exist_ok=True)
                archived = partial_dir / filename
                if not archived.exists():
                    shutil.copy2(old_output, archived)
                partial_hashes[filename] = p.sha256(archived)

        entry = {"unit_id": unit_id, "unit_key": list(key), "attempt": 1,
                 "status": "STARTED", "started_utc": _utc(),
                 "r1_checkpoint_sha256": expected_cp_hashes[unit_id],
                 "unit_input_sha256": input_digest, "resource_gate": gate_state,
                 "archived_partial_output_sha256": partial_hashes}
        ledger["attempts"].append(entry)
        _write(LEDGER_PATH, ledger)

        started = datetime.now(timezone.utc)
        try:
            result = p._execute_unit_bounded(key, unit_records, relations, unit_dir, attempt_count=2)
        except BaseException as exc:
            result = {"status": "BLOCKED", "reason": f"{type(exc).__name__}:{exc}",
                      "runtime_seconds": (datetime.now(timezone.utc) - started).total_seconds(),
                      "peak_rss_bytes": None, "child_pid": None, "child_exitcode": None,
                      "ipc_error": None, "worker_traceback": None}

        receipt = {
            "schema": "shb-v4-r2-unit-recovery-receipt/1", "unit_id": unit_id,
            "unit_key": list(key), "status": result.get("status"),
            "reason": result.get("reason"), "started_utc": started.isoformat(timespec="seconds"),
            "finished_utc": _utc(), "attempt": 1, "attempt_count_after": 2,
            "source_cells": len(unit_records), "unit_input_sha256": input_digest,
            "r1_checkpoint_sha256": expected_cp_hashes[unit_id],
            "child_pid": result.get("child_pid"), "child_exitcode": result.get("child_exitcode"),
            "ipc_error": result.get("ipc_error"), "worker_traceback": result.get("worker_traceback"),
            "runtime_seconds": result.get("runtime_seconds"),
            "peak_rss_bytes": result.get("peak_rss_bytes"),
            "resource_limits": {"max_unit_wall_seconds": p.MAX_UNIT_WALL_SECONDS,
                                "max_group_rss_bytes": p.MAX_GROUP_RSS,
                                "minimum_available_ram_bytes": p.MIN_AVAILABLE_RAM,
                                "concurrency": 1},
            "resource_gate": gate_state, "archived_partial_output_sha256": partial_hashes,
        }

        if result.get("status") == "PASS":
            new_checkpoint = {
                "schema": "shb-v4-unit-checkpoint/1", "unit_id": unit_id, "unit_key": list(key),
                "unit_input_sha256": input_digest, "status": "PASS", "attempt_count": 2,
                "retry_count": 1, "resource_resume_count": 0, "crash_recovery_count": 0,
                "recovery_attempt": 1, "recovery_origin_checkpoint_sha256": expected_cp_hashes[unit_id],
                "started_utc": receipt["started_utc"], "finished_utc": receipt["finished_utc"],
                "runtime_seconds": result["runtime_seconds"], "peak_rss_bytes": result["peak_rss_bytes"],
                "source_cells": len(unit_records), "outputs": result["outputs"], "gate_state": gate_state,
                "worker_pid": result.get("child_pid"), "worker_exitcode": result.get("child_exitcode"),
            }
            p.write_json(checkpoint_path, new_checkpoint)
            if not p._unit_checkpoint_valid(unit_dir, input_digest):
                receipt["status"] = "BLOCKED"
                receipt["reason"] = "RECOVERED_OUTPUT_OR_CHECKPOINT_HASH_VALIDATION_FAILED"
            else:
                receipt["status"] = "PASS"
                receipt["outputs"] = result["outputs"]
        else:
            receipt["status"] = "BLOCKED"
            try:
                p.write_json(checkpoint_path, {**checkpoint, "status": "BLOCKED",
                                               "attempt_count": 2, "retry_count": 1,
                                               "recovery_attempt": 1,
                                               "recovery_reason": result.get("reason"),
                                               "recovery_finished_utc": receipt["finished_utc"],
                                               "recovery_diagnostics": {"child_pid": result.get("child_pid"),
                                                                         "child_exitcode": result.get("child_exitcode"),
                                                                         "ipc_error": result.get("ipc_error")}})
            except OSError as exc:
                receipt["checkpoint_update_error"] = f"{type(exc).__name__}:{exc}"

        receipts.append(receipt)
        ledger["attempts"][-1].update({"status": receipt["status"],
                                       "finished_utc": receipt["finished_utc"],
                                       "receipt_index": len(receipts) - 1})
        ledger["updated_utc"] = _utc()
        _write(LEDGER_PATH, ledger)
        _write(RECEIPTS_PATH, {"schema": "shb-v4-r2-unit-recovery-receipts/1", "receipts": receipts})

    return receipts


def _numbers(rows: list[dict[str, str]], column: str) -> list[float]:
    values = []
    for row in rows:
        value = row.get(column, "")
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(number):
            values.append(number)
    return values


def _median(rows: list[dict[str, str]], column: str) -> float | None:
    values = _numbers(rows, column)
    return float(np.median(values)) if values else None


def _summarize_outputs(recovery_receipts: list[dict[str, Any]], run_result: dict[str, Any]) -> dict[str, Any]:
    agreement = p.read_csv(p.V4 / "V4_MEASUREMENT_AGREEMENT.csv")
    network = p.read_csv(p.V4 / "V4_NETWORK_DEPENDENCE.csv")
    temporal = p.read_csv(p.V4 / "V4_TEMPORAL_ROBUSTNESS.csv")
    degree = p.read_csv(p.V4 / "V4_DEGREE_SENSITIVITY.csv")
    selection = json.loads((p.V4 / "V4_SELECTION_BIAS_SUMMARY.json").read_text(encoding="utf-8"))
    by_window = {}
    for cls in ("ANNUAL", "ROLLING3", "ROLLING5", "POOLED"):
        rows = [row for row in agreement if row.get("window_class") == cls]
        by_window[cls] = {"comparisons": len(rows),
                          "spearman_median": _median(rows, "spearman_rho_best1"),
                          "kendall_tau_b_median": _median(rows, "kendall_tau_b_best1"),
                          "reversal_frequency_median": _median(rows, "reversal_frequency")}
    weight = defaultdict(list)
    layer = defaultdict(list)
    for row in agreement:
        weight[row.get("weight_stratum", "UNSPECIFIED")].append(row)
        layer[row.get("network_layer", "UNSPECIFIED")].append(row)
    degree_rhos = _numbers(degree, "degree_aligned_spearman")
    return {
        "status": "PASS" if all(r.get("status") == "PASS" for r in recovery_receipts) else "PARTIAL",
        "units_total": int(run_result.get("run", {}).get("analysis_units", 108)),
        "units_pass": int(run_result.get("run", {}).get("units_completed", 0)),
        "units_blocked": int(run_result.get("run", {}).get("units_blocked", 0)),
        "recovery_attempted": len(recovery_receipts),
        "recovery_pass": sum(r.get("status") == "PASS" for r in recovery_receipts),
        "recovery_blocked": sum(r.get("status") != "PASS" for r in recovery_receipts),
        "agreement_rows": len(agreement), "agreement_medians": {
            "spearman_rho": _median(agreement, "spearman_rho_best1"),
            "kendall_tau_b": _median(agreement, "kendall_tau_b_best1"),
            "reversal_frequency": _median(agreement, "reversal_frequency"),
            "common_nodes_median": _median(agreement, "n_common_defined")},
        "window_sensitivity": by_window,
        "same_weight_cross_weight": {k: {"rows": len(v),
                                          "spearman_median": _median(v, "spearman_rho_best1"),
                                          "tau_b_median": _median(v, "kendall_tau_b_best1"),
                                          "reversal_median": _median(v, "reversal_frequency")}
                                     for k, v in sorted(weight.items())},
        "network_layer_summary": {k: {"rows": len(v),
                                      "spearman_median": _median(v, "spearman_rho_best1"),
                                      "tau_b_median": _median(v, "kendall_tau_b_best1"),
                                      "reversal_median": _median(v, "reversal_frequency")}
                                 for k, v in sorted(layer.items())},
        "degree_sensitivity_rows": len(degree),
        "degree_aligned_spearman_median": float(np.median(degree_rhos)) if degree_rhos else None,
        "network_dependence_rows": len(network), "temporal_summary_rows": len(temporal),
        "selection_bias": selection,
        "run_audit_status": run_result.get("audit_status"),
        "p4_verdict": "BENCHMARK_PARTIAL_WITH_BLOCKERS",
        "interpretation_limit": "descriptive exploratory association; no causal interpretation; repeated windows are dependent",
    }


def _write_r2_reports(summary: dict[str, Any], receipts: list[dict[str, Any]]) -> None:
    pilot = json.loads((p.V4 / "V4_PILOT_RECEIPT.json").read_text(encoding="utf-8"))
    normalized = json.loads((p.V4 / "V4_NAMED_CASE_REPRODUCTION_RECEIPT.json").read_text(encoding="utf-8"))
    recovery_lines = [
        "# Structural Hole Benchmark V4.1：有界恢復報告", "",
        f"產生時間：{_utc()}。R1 保持唯讀，恢復工作只寫入 `{p.V4}`。", "",
        f"R1 原始狀態：108 單元，103 PASS，5 BLOCKED；R1 manifest 570 項已逐項驗證。",
        f"本次允許且只允許 {len(RECOVERY_SPECS)} 個原 BLOCKED 單元，各最多一次受控恢復。",
        f"恢復結果：{summary['recovery_pass']} PASS、{summary['recovery_blocked']} BLOCKED；",
        f"彙整後：{summary['units_pass']}/{summary['units_total']} PASS、{summary['units_blocked']} BLOCKED。", "",
        "## 單元診斷與資源", "",
        "| Unit ID | Layer / window | 狀態 | Worker exit | Pipe / error | 秒 | Peak RSS MiB |", "|---|---|---:|---:|---|---:|---:|",
    ]
    for item in receipts:
        layer_name, window = RECOVERY_SPECS[item["unit_id"]]
        peak = item.get("peak_rss_bytes")
        rss = f"{peak / 1024**2:.1f}" if isinstance(peak, (int, float)) else "—"
        ipc = item.get("ipc_error") or item.get("reason") or "—"
        recovery_lines.append(
            f"| `{item['unit_id']}` | {layer_name} / {window} | {item['status']} | "
            f"{item.get('child_exitcode')} | `{str(ipc)[:150]}` | "
            f"{item.get('runtime_seconds', 0):.3f} | {rss} |"
        )
    recovery_lines += [
        "", "R1 沒有記錄 worker exit code、child traceback 或每單元完整 stdout/stderr；因此四筆 R1 BrokenPipe 的歷史根因無法由舊收據唯一判定。R1 gate 可用 RAM 超過 15 GB，且五格皆非 RESOURCE_BLOCKED；沒有 OOM 證據。R2 regression 以 spawn child 無 payload 結束重現 EOF/WinError 109 的失敗模式，修補後保留 IPC 錯誤與 exit code。",
        "", "2016 Assignee 的 R1 失敗發生於 `CHECKPOINT.json.tmp -> CHECKPOINT.json` 替換。R2 用 Windows 不允許 delete-share 的開啟 handle 重現 PermissionError，驗證有界重試不會破壞舊 checkpoint，解除 handle 後替換成功。歷史 handle 的持有者仍無法追溯。", "",
        "修補採唯一暫存檔名；PermissionError 最多嘗試 4 次、延遲 0.05/0.10/0.20 秒；仍失敗即停止。每個原失敗 unit 限一次 recovery，未執行 103 個 R1 PASS 單元。", "",
    ]
    (p.V4 / "V4_R2_RECOVERY_REPORT_ZH.md").write_text("\n".join(recovery_lines), encoding="utf-8")

    med = summary["agreement_medians"]
    final_lines = [
        "# Structural Hole Benchmark V4.1：最終實證報告", "",
        f"分析判定：{'V4_ANALYSIS_COMPLETE' if summary['units_pass'] == 108 and summary['units_blocked'] == 0 else 'V4_COMPLETED_PARTIAL'}。",
        "P4 基準判定仍是 `BENCHMARK_PARTIAL_WITH_BLOCKERS`（Accepted 2,632；Reuse 275；有效 Blocked 7,781；READY 0）。本報告是既有已接受結果的描述性比較，不構成因果證據。", "",
        "## 執行與一致性", "",
        f"108 個 analysis units 中 {summary['units_pass']} PASS、{summary['units_blocked']} BLOCKED；恢復五格 {summary['recovery_pass']} PASS、{summary['recovery_blocked']} BLOCKED。",
        f"共 {summary['agreement_rows']:,} 組共同定義節點比較；Spearman 中位數 {med['spearman_rho']:.6f}，Kendall tau-b 中位數 {med['kendall_tau_b']:.6f}，節點排序反轉比例中位數 {med['reversal_frequency']:.6f}。共同節點數中位數 {med['common_nodes_median']:.0f}。", "",
        "排名反轉比例的分母是每組比較中的可比較節點對；方法方向依凍結 mapping，ties 使用平均排名。跨組彙總是描述性摘要，方法對、節點與時間窗重複，不計作獨立觀測。", "",
        "### 年度與時間窗敏感度", "",
        "| 時間窗 | 比較數 | rho 中位數 | tau-b 中位數 | 反轉比例中位數 |", "|---|---:|---:|---:|---:|",
    ]
    for cls, item in summary["window_sensitivity"].items():
        recovery_lines.append("") if False else None
        final_lines.append(
            f"| {cls} | {item['comparisons']} | {item['spearman_median']:.6f} | "
            f"{item['kendall_tau_b_median']:.6f} | {item['reversal_frequency_median']:.6f} |"
        )
    final_lines += ["", "年度 2016–2025 是主要範圍；Rolling3、Rolling5 與 Pooled 為敏感度分析，重疊時間窗不可當作獨立樣本。", "",
                    "## Degree 與網絡情境", "",
                    f"Degree sensitivity 有 {summary['degree_sensitivity_rows']:,} 列；native score rank 與 degree rank 關聯的中位數為 {summary['degree_aligned_spearman_median']:.6f}。這是相關描述，不表示 degree 導致測度差異。", "",
                    f"Network dependence 有 {summary['network_dependence_rows']:,} 列，逐 network layer、weight stratum 與共同節點集合分層；Clustering/community 不在本輪推估，維持 NEEDS_RESEARCH_REVIEW。", "",
                    "Weight strata 摘要：", "",
                    "| Weight stratum | 比較數 | rho 中位數 | tau-b 中位數 | 反轉比例中位數 |", "|---|---:|---:|---:|---:|",
                   ]
    for stratum, item in summary["same_weight_cross_weight"].items():
        final_lines.append(f"| {stratum} | {item['rows']} | {item['spearman_median']:.6f} | {item['tau_b_median']:.6f} | {item['reversal_median']:.6f} |")
    final_lines += ["", "Network layer 摘要：", "", "| Network layer | 比較數 | rho 中位數 | tau-b 中位數 | 反轉比例中位數 |", "|---|---:|---:|---:|---:|"]
    for layer_name, item in summary["network_layer_summary"].items():
        final_lines.append(f"| {layer_name} | {item['rows']} | {item['spearman_median']:.6f} | {item['tau_b_median']:.6f} | {item['reversal_median']:.6f} |")
    final_lines += [
                    "",
                    "### 2017 B27J／G02C 與 RSH 版本", "",
                    f"本輪 production pilot 的 raw RSH：B27J constraint/RSH 排名 {pilot['b27j_g02c']['B27J']['rank_constraint_best1']:.0f}/{pilot['b27j_g02c']['B27J']['rank_rsh_best1']:.0f}；G02C 為 {pilot['b27j_g02c']['G02C']['rank_constraint_best1']:.0f}/{pilot['b27j_g02c']['G02C']['rank_rsh_best1']:.0f}，named pair reversed={pilot['b27j_g02c']['B27J']['relative_order_reversed']}。",
                    f"歷史案例使用 normalized RSH：B27J constraint/normalized-RSH 排名 {normalized['named_nodes']['B27J']['constraint_rank_best1']:.0f}/{normalized['named_nodes']['B27J']['RSH_normalized_rank_best1']:.0f}；G02C 為 {normalized['named_nodes']['G02C']['constraint_rank_best1']:.0f}/{normalized['named_nodes']['G02C']['RSH_normalized_rank_best1']:.0f}，反轉={normalized['named_pair_order_reversed']}。normalized-RSH 的 rho/tau-b 為 {normalized['rank_metrics']['spearman_rho']:.6f}/{normalized['rank_metrics']['kendall_tau_b']:.6f}。兩者是不同輸出版本，不能混併；此差異不裁定哪個構念是研究上的首選。", "",
                    "## Blocked selection 與限制", "",
                    f"Accepted {summary['selection_bias']['counts']['accepted_cells']:,}、有效 Blocked {summary['selection_bias']['counts']['effective_blocked_cells']:,}；Accepted/(Accepted+Blocked)={summary['selection_bias']['overall_inclusion_rate']:.4%}。Reuse、N/A、extension 與 equivalence 另列。狀態 `{summary['selection_bias'].get('status')}`。Blocked cells 沒有節點分數，因此無法識別 outcome-level selection bias 的方向，也不作 missing-at-random 假設。", "",
                    "V4 結果屬探索性實證；沒有因果推論、沒有把高相關宣稱為數學等價，也沒有將不同節點域或網絡表示混算。P4 Benchmark 仍未完成。", "",
                    "## 可重現來源", "",
                    "數字由 R2 的 `V4_MEASUREMENT_AGREEMENT.csv`、`V4_NETWORK_DEPENDENCE.csv`、`V4_DEGREE_SENSITIVITY.csv`、`V4_TEMPORAL_ROBUSTNESS.csv` 與 `V4_SELECTION_BIAS_SUMMARY.json` 即時彙總；逐 unit 證據列於 R2 recovery receipts 與 output manifest。", ""]
    (p.V4 / "V4_R2_FINAL_RESEARCH_REPORT_ZH.md").write_text("\n".join(final_lines), encoding="utf-8")

    limitations = [
        "# V4.1 Remaining Limitations", "",
        f"- P4 remains BENCHMARK_PARTIAL_WITH_BLOCKERS: 7,781 effective Blocked, READY 0; this phase did not unlock or run P4 cells.",
        f"- V4 recovery outcome: {summary['recovery_pass']}/5 passed; {summary['recovery_blocked']} remain blocked.",
        "- R1 did not retain BrokenPipe child exit codes or worker tracebacks; historical causes remain unresolved even if R2 recovery succeeds.",
        "- Historical Windows checkpoint lock owner for the R1 PermissionError is unknown; R2 reproduced the failure mode under an exclusive handle and validated bounded recovery.",
        "- Clustering, community assignment, and local density remain NEEDS_RESEARCH_REVIEW where no validated frozen definition exists.",
        "- Blocked cells lack node outcomes; outcome-level selection bias and missing-at-random status cannot be estimated.",
        "- Rolling and pooled time windows overlap; summaries are descriptive and not independent observations.",
        "- Cross-method association and ranking reversals are exploratory, non-causal, and do not establish construct equivalence.",
        "- Raw RSH and normalized RSH remain separate result variants.", "",
    ]
    (p.V4 / "V4_R2_REMAINING_LIMITATIONS.md").write_text("\n".join(limitations), encoding="utf-8")


def _write_r2_manifest_and_receipt(summary: dict[str, Any], run_result: dict[str, Any],
                                    recovery_receipts: list[dict[str, Any]]) -> None:
    exclude = {"V4_R2_OUTPUT_MANIFEST.csv", "V4_R2_AUTOMATED_AUDIT_RECEIPT.json",
               "V4_R2_FINAL_SHA256.json", "RUNNER_STATUS.json", "RUNNER_PROGRESS.json"}
    rows = []
    for path in sorted(p.V4.rglob("*")):
        if not path.is_file() or path.name in exclude or path.name.endswith(".tmp"):
            continue
        relative = str(path.relative_to(p.V4)).replace("\\", "/")
        if relative.startswith("logs/v4_runner.") or relative == "logs/v4_runner.jsonl":
            continue
        rows.append({"path": relative, "bytes": path.stat().st_size, "sha256": p.sha256(path)})
    p.write_csv(p.V4 / "V4_R2_OUTPUT_MANIFEST.csv", rows, ["path", "bytes", "sha256"])
    manifest_sha = p.sha256(p.V4 / "V4_R2_OUTPUT_MANIFEST.csv")
    audit = json.loads((p.V4 / "V4_AUTOMATED_AUDIT_RECEIPT.json").read_text(encoding="utf-8"))
    receipt = {
        "schema": "shb-v4-r2-automated-audit/1",
        "status": "V4_ANALYSIS_COMPLETE" if summary["units_pass"] == 108 and summary["units_blocked"] == 0
                  and audit.get("status") == "PASS" else "V4_COMPLETED_PARTIAL",
        "r2_run_dir": str(p.V4), "r1_baseline": str(R1),
        "r1_output_manifest_sha256": json.loads((RECOVERY / "V4_R2_BASELINE_BINDING.json").read_text(encoding="utf-8"))["r1_output_manifest_sha256"],
        "r2_analysis_contract_sha256": p.sha256(p.V4 / "config" / "V4_ANALYSIS_CONTRACT.json"),
        "r2_test_receipt_sha256": p.sha256(p.V4 / "V4_TEST_RECEIPT.json"),
        "r2_preflight_receipt_sha256": p.sha256(p.V4 / "V4_PREFLIGHT_RECEIPT.json"),
        "r2_pilot_receipt_sha256": p.sha256(p.V4 / "V4_PILOT_RECEIPT.json"),
        "pipeline_audit_status": audit.get("status"), "unit_summary": summary,
        "recovery_receipt_sha256": p.sha256(RECEIPTS_PATH),
        "output_manifest_path": str(p.V4 / "V4_R2_OUTPUT_MANIFEST.csv"),
        "output_manifest_sha256": manifest_sha, "output_manifest_rows": len(rows),
        "p4_queue_sha256": summary["selection_bias"].get("queue_sha256"),
        "p4_verdict": "BENCHMARK_PARTIAL_WITH_BLOCKERS",
        "runner_status": "FOREGROUND_BOUNDED_RUN_FINISHED; no background runner remains",
        "r1_and_p4_mutated": False,
    }
    _write(p.V4 / "V4_R2_AUTOMATED_AUDIT_RECEIPT.json", receipt)
    final_sha = {
        "schema": "shb-v4-r2-final-sha256/1",
        "files": {name: p.sha256(p.V4 / name) for name in (
            "V4_R2_RECOVERY_REPORT_ZH.md", "V4_R2_FINAL_RESEARCH_REPORT_ZH.md",
            "V4_R2_REMAINING_LIMITATIONS.md", "V4_R2_AUTOMATED_AUDIT_RECEIPT.json",
            "V4_R2_OUTPUT_MANIFEST.csv", "V4_R2_UNIT_RECOVERY_RECEIPTS.json",
            "V4_R2_ATTEMPT_LEDGER.json", "V4_TEST_RECEIPT.json", "V4_PREFLIGHT_RECEIPT.json",
            "V4_PILOT_RECEIPT.json", "V4_AUTOMATED_AUDIT_RECEIPT.json")},
        "output_manifest_sha256": manifest_sha, "output_manifest_rows": len(rows),
    }
    _write(p.V4 / "V4_R2_FINAL_SHA256.json", final_sha)


def main() -> int:
    if Path(__file__).resolve().parent.parent != p.V4:
        raise RuntimeError("R2 recovery script is not running from its canonical sidecar")
    _bind_and_verify_r1()
    records, preflight = p.load_verified_preflight_manifest()
    pilot = json.loads((p.V4 / "V4_PILOT_RECEIPT.json").read_text(encoding="utf-8"))
    if pilot.get("status") != "PASS" or pilot.get("input_manifest_sha256") != p.sha256(p.V4 / "V4_INPUT_MANIFEST.csv"):
        raise RuntimeError("R2 bounded recovery requires a passing pilot bound to the current input manifest")
    receipts = _recover_only_allowlisted(records, preflight)
    run_result = p.run_full()
    summary = _summarize_outputs(receipts, run_result)
    _write_r2_reports(summary, receipts)
    _write_r2_manifest_and_receipt(summary, run_result, receipts)
    print(json.dumps({"status": summary["status"], "summary": summary,
                      "recovery_receipts": str(RECEIPTS_PATH)}, ensure_ascii=False))
    return 0 if summary["units_blocked"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
