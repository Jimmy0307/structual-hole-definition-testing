"""Reproduce the historical 2017 B27J/G02C case from bound Accepted outputs."""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import pandas as pd
from scipy.stats import kendalltau

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import v4_pipeline as pipeline  # noqa: E402
from v4_core import compare_scores, exact_pair_counts  # noqa: E402


def main() -> int:
    started = time.perf_counter()
    v4 = pipeline.V4
    preflight_path = v4 / "V4_PREFLIGHT_RECEIPT.json"
    preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
    input_manifest = v4 / "V4_INPUT_MANIFEST.csv"
    if preflight.get("status") != "PASS" or pipeline.sha256(input_manifest) != preflight.get("input_manifest_sha256"):
        raise RuntimeError("named-case reproduction requires the current passing hash-bound preflight")

    wanted = {
        "F01|constraint_binary|CPC_subclass_projection|year_2017",
        "F03|RSH_binary_sociocentric|CPC_subclass_projection|year_2017",
    }
    records = {r["queue_id"]: r for r in pipeline.read_csv(input_manifest) if r.get("queue_id") in wanted}
    if set(records) != wanted:
        raise RuntimeError("one or both frozen 2017 Accepted pilot records are missing")
    constraint = records["F01|constraint_binary|CPC_subclass_projection|year_2017"]
    rsh = records["F03|RSH_binary_sociocentric|CPC_subclass_projection|year_2017"]
    pipeline._verify_record_bound_files(constraint)
    pipeline._verify_record_bound_files(rsh)
    if (constraint["network_fingerprint_sha256"] != rsh["network_fingerprint_sha256"]
            or constraint["cohort_fingerprint_sha256"] != rsh["cohort_fingerprint_sha256"]):
        raise RuntimeError("named-case methods do not share an exact graph and cohort")

    constraint_frame = pd.read_parquet(constraint["result_path"], columns=["node_id", "constraint"])
    rsh_frame = pd.read_parquet(rsh["result_path"], columns=["node_id", "RSH_normalized"])
    common = constraint_frame.merge(rsh_frame, on="node_id", how="inner", validate="one_to_one")
    common = common[pd.notna(common["constraint"]) & pd.notna(common["RSH_normalized"])].copy()
    ids = common["node_id"].astype(str).tolist()
    constraint_values = common["constraint"].to_numpy(dtype="float64")
    normalized_values = common["RSH_normalized"].to_numpy(dtype="float64")
    if not all(math.isfinite(float(v)) for v in constraint_values) or not all(math.isfinite(float(v)) for v in normalized_values):
        raise RuntimeError("named-case common scores contain non-finite values")

    metrics, constraint_rank, normalized_rank, _ = compare_scores(
        ids, constraint_values, normalized_values, "INVERSE", "DIRECT", pipeline.TOP_FRACTION
    )
    exact = exact_pair_counts(constraint_rank, normalized_rank)
    scipy_tau = float(kendalltau(constraint_rank, normalized_rank, variant="b", method="asymptotic").statistic)
    if (int(exact["discordant_pairs"]) != int(metrics["discordant_pairs"])
            or not math.isclose(float(metrics["kendall_tau_b"]), scipy_tau, rel_tol=0.0, abs_tol=1e-12)):
        raise RuntimeError("named-case Fenwick/SciPy independent numerical checks disagree")

    position = {node: i for i, node in enumerate(ids)}
    named = {}
    for node in ("B27J", "G02C"):
        i = position[node]
        named[node] = {
            "constraint": float(constraint_values[i]),
            "constraint_rank_best1": float(constraint_rank[i]),
            "RSH_normalized": float(normalized_values[i]),
            "RSH_normalized_rank_best1": float(normalized_rank[i]),
        }
    reversed_order = bool(
        (constraint_rank[position["B27J"]] - constraint_rank[position["G02C"]])
        * (normalized_rank[position["B27J"]] - normalized_rank[position["G02C"]]) < 0
    )
    expected = {
        "B27J_constraint_rank": 641.0, "B27J_RSH_normalized_rank": 117.0,
        "G02C_constraint_rank": 267.0, "G02C_RSH_normalized_rank": 473.0,
        "spearman_best_rank": 0.8305, "kendall_tau_b": 0.6636,
    }
    reproduced = (
        len(ids) == 664
        and named["B27J"]["constraint_rank_best1"] == expected["B27J_constraint_rank"]
        and named["B27J"]["RSH_normalized_rank_best1"] == expected["B27J_RSH_normalized_rank"]
        and named["G02C"]["constraint_rank_best1"] == expected["G02C_constraint_rank"]
        and named["G02C"]["RSH_normalized_rank_best1"] == expected["G02C_RSH_normalized_rank"]
        and math.isclose(float(metrics["spearman_rho"]), expected["spearman_best_rank"], abs_tol=0.0001)
        and math.isclose(float(metrics["kendall_tau_b"]), expected["kendall_tau_b"], abs_tol=0.0001)
        and reversed_order
    )
    receipt = {
        "schema": "shb-v4-named-case-reproduction/1",
        "status": "PASS" if reproduced else "MISMATCH",
        "classification": "EXPLORATORY_HISTORICAL_CASE_REPRODUCTION",
        "primary_contract_unchanged": True,
        "primary_r12_rsh_column": "RSH (raw)",
        "historical_case_sensitivity_column": "RSH_normalized (already present in Accepted result; no native algorithm recomputation)",
        "created_utc": pipeline.utc_now(),
        "script_sha256": pipeline.sha256(Path(__file__)),
        "input_manifest_sha256": pipeline.sha256(input_manifest),
        "preflight_receipt_sha256": pipeline.sha256(preflight_path),
        "queue_sha256": preflight["queue_sha256"],
        "queue_ids": sorted(wanted),
        "accepted_receipt_sha256": {r["queue_id"]: r["receipt_sha256_actual"] for r in records.values()},
        "accepted_result_sha256": {r["queue_id"]: r["result_sha256_actual"] for r in records.values()},
        "graph_fingerprint": constraint["network_fingerprint_sha256"],
        "cohort_fingerprint": constraint["cohort_fingerprint_sha256"],
        "common_defined_nodes": len(ids),
        "named_nodes": named,
        "named_pair_order_reversed": reversed_order,
        "rank_metrics": {k: v for k, v in metrics.items() if k != "reversal_exposure"},
        "oracle_crosscheck": {
            "status": "PASS", "method": "Fenwick exact discordance count plus independent SciPy Kendall tau-b",
            "fenwick_discordant_pairs": int(exact["discordant_pairs"]),
            "compiled_discordant_pairs": int(metrics["discordant_pairs"]),
            "scipy_kendall_tau_b": scipy_tau,
        },
        "historical_reference_values": expected,
        "reproduced_historical_reference": reproduced,
        "runtime_seconds": time.perf_counter() - started,
        "note": "This normalized-RSH case is kept separate from the frozen R12 primary comparison using raw RSH.",
    }
    output = v4 / "V4_NAMED_CASE_REPRODUCTION_RECEIPT.json"
    pipeline.write_json(output, receipt)
    report = [
        "# V4 Named Case Reproduction Supplement",
        "",
        "The historical 2017 CPC subclass B27J/G02C reversal is reproduced from the two hash-verified Accepted result Parquets.",
        "The frozen R12 primary comparison uses `RSH` raw. The historical case uses the already-produced `RSH_normalized` output column. They are separate score definitions and are not pooled or substituted.",
        "",
        f"Status: `{receipt['status']}`; common nodes: {len(ids)}; reversal: `{reversed_order}`.",
        "",
        "| Node | Constraint score / rank (lower is preferred) | Normalized RSH score / rank (higher is preferred) |",
        "|---|---:|---:|",
        f"| B27J | {named['B27J']['constraint']:.9f} / {named['B27J']['constraint_rank_best1']:.0f} | {named['B27J']['RSH_normalized']:.9f} / {named['B27J']['RSH_normalized_rank_best1']:.0f} |",
        f"| G02C | {named['G02C']['constraint']:.9f} / {named['G02C']['constraint_rank_best1']:.0f} | {named['G02C']['RSH_normalized']:.9f} / {named['G02C']['RSH_normalized_rank_best1']:.0f} |",
        "",
        f"Across all {len(ids)} common defined nodes, Spearman correlation of preferred ranks is {metrics['spearman_rho']:.6f}; Kendall tau-b is {metrics['kendall_tau_b']:.6f}. Fenwick exact discordance and independent SciPy tau-b checks passed.",
        "",
        "This is an exploratory named-case reproduction. It verifies the numeric case under the historical normalized-RSH definition; it does not establish causal mechanism or generalize beyond this accepted network/window.",
        "",
    ]
    (v4 / "V4_NAMED_CASE_REPRODUCTION_SUPPLEMENT_ZH.md").write_text("\n".join(report), encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if reproduced else 2


if __name__ == "__main__":
    raise SystemExit(main())
