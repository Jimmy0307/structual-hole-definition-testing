"""Build current 2016 coverage ledger and combined available-comparison CSV."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

import pandas as pd

REV = Path(__file__).resolve().parent


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


STATUS_ROWS = [
    ("overall", "all_2016", "all_requested_families", "BENCHMARK_PARTIAL_WITH_BLOCKERS", "2016 primary grant cohort", "RESUME_STATE_20261204.json", "Not all layers, variants, provenance, and outcome gates completed"),
    ("assignee", "binary_projection", "degree_constraint_ES_efficiency_P_Q_PQ_JS7", "PASS_FULL", "43,414 observed assignees; 6,153 nonisolates", "assignee_2016/EXECUTION_RECEIPT.json", "Binary undirected O=1 retrospective assignee proxy"),
    ("assignee", "count_weighted_projection", "weighted_constraint_ES_efficiency", "PASS_FULL", "43,414 observed assignees", "projection_bias/PROJECTION_BIAS_RECEIPT.json", "Count weights are shared-patent frequency"),
    ("assignee", "fractional_projection", "weighted_constraint_ES_efficiency", "PASS_FULL", "43,414 observed assignees", "projection_bias/PROJECTION_BIAS_RECEIPT.json", "Each pair contributes 1/(team size-1) per patent"),
    ("assignee", "count_weighted_projection", "JS_seven_term_O1", "PASS_FULL", "43,414 observed assignees", "weighted_js/WEIGHTED_JS_RECEIPT.json", "Independent references on sampled egos; O=1 convention"),
    ("assignee", "binary_projection", "ISH_and_RSH", "PASS_FULL", "43,414 observed assignees", "extended/EXTENDED_RECEIPT.json", "ISH and binary sociocentric RSH; weighted RSH not run"),
    ("assignee", "native_incidence", "BC18_Eqs6-8", "PASS_FULL", "43,414 assignees; 6,153 positive same-class contacts", "native_two_mode/NATIVE_TWO_MODE_RECEIPT.json", "Weighted native Eqs9-10 not computed"),
    ("assignee", "native_incidence", "Opsahl_simple_four_path_six_cycle", "PASS_FULL", "1,492 egos with nonempty denominator", "opsahl/OPSAHL_RECEIPT.json", "Corrected simple path and six-cycle definition"),
    ("CPC subgroup symbols", "binary_projection", "Burt_core_and_closure", "PASS_FULL", "163,939 symbols", "cpc/group_metrics/EXECUTION_RECEIPT.json", "Classification-code topology, not actor brokerage"),
    ("CPC subgroup symbols", "binary_projection", "P_Q_PQ", "PASS_FULL", "163,939 symbols; 125,736 P-positive", "cpc_pair_quality/PAIR_QUALITY_RECEIPT.json", "Whole-graph common-neighbor definition; Q undefined when P=0"),
    ("CPC subgroup symbols", "binary_projection", "all_node_method_comparison", "PASS_FULL", "163,939 symbols", "cpc_pair_quality/CPC_GROUP_COMPARISON_RECEIPT_20261204.json", "Descriptive saved-output comparison; no universal winner inference"),
    ("CPC subgroup symbols", "binary_projection", "JS_seven_term_O1", "BLOCKED_RESOURCE", "163,939 symbols", "cpc/JS7_RESOURCE_PREFLIGHT_20261204.json", "No full values computed; sampled cost estimate only"),
    ("CPC subgroup symbols", "weighted_or_fractional_projection", "weighted_core_and_JS7", "NOT_STARTED", "163,939 symbols", "METHOD_VARIANT_LAYER_STATUS.csv", "No full CPC weighted/fractional execution"),
    ("CPC subgroup symbols", "native_incidence", "BC18_native_two_mode", "NOT_STARTED", "163,939 symbols", "METHOD_VARIANT_LAYER_STATUS.csv", "No full CPC native calculation"),
    ("CPC subclass", "binary_projection", "binary_core_and_P_Q_PQ", "PASS_FULL", "665 subclasses", "cpc/subclass/METRIC_PARITY_RECEIPT.json", "Parent parity and all-node sparse output"),
    ("CPC subclass", "count_weighted_projection", "weighted_constraint_ES_efficiency", "PASS_FULL", "665 symbols; 664 nonisolates", "cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json", "Co-assignment count weights; count JS7 separately completed; classification topology only"),
    ("CPC subclass", "fractional_weighted_projection", "weighted_constraint_ES_efficiency", "PASS_FULL", "665 symbols; 664 nonisolates", "cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json", "Per-patent 1/(subclass count-1) weights; fractional JS7 not computed; classification topology only"),
    ("CPC subclass", "binary_projection", "JS_seven_binary_O1", "PASS_FULL", "665 symbols; 664 nonisolates", "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json", "Johnson-Sasson Eq. 4, O=1; cubic oracle and reconstruction passed; taxonomy topology only"),
    ("CPC subclass", "count_weighted_projection", "JS_seven_count_O1", "PASS_FULL", "665 symbols; 664 nonisolates", "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json", "Count-weighted Johnson-Sasson Eq. 4, O=1; taxonomy topology only"),
    ("CPC subclass", "fractional_weighted_projection", "JS_seven_fractional_O1", "PASS_FULL", "665 symbols; 664 nonisolates", "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json", "Fractional-weighted Johnson-Sasson Eq. 4, O=1; taxonomy topology only"),
    ("citations", "directed_grant_citation", "historical_target_and_lag_audit", "PASS_PARTIAL", "5,624,578 raw edges from 303,049 2016 citing grants", "citation/VALIDATION_RECEIPT.json", "323,944 targets unindexed with unknown coverage; preserve negative-lag/future edges in audit"),
    ("inventor", "projection_and_incidence", "all_variants", "BLOCKED_EXTERNAL_DATA", "Not established", "RESUME_STATE_20261204.json", "Official source archive/release not locally available; ODP access needs authentication"),
    ("AI_Decision", "assignee_projection", "strict_subgroup_descriptive_scores", "PASS_PARTIAL", "216 patents; 144 assignee nodes", "assignee_2016/NODE_LEVEL_METRIC_COMPARISON.parquet", "Tagged nodes scored in all-utility graph; not an AI-only induced graph"),
    ("2016_outputs", "selected_outputs", "JS_covariance_interaction_matrices", "PASS_FULL", "6,153 nonisolates and 2,333 degree>=2", "assignee_2016/JS_COVARIANCE_AUDIT_RECEIPT_20261204.json", "Population covariance ddof=0; signed attribution, not causal"),
    ("2016_sources", "raw_bulk_provenance", "official_release_identity", "BLOCKED_EXTERNAL_DATA", "Local snapshot only", "data_index/ and decade_data/", "SHA256 verifies local bytes but not official release identity or as-of vintage"),
]


def build_status() -> Path:
    out = REV / "03_2016_BENCHMARK_STATUS.csv"
    fields = ["track", "network_layer", "variant", "status", "eligible_population", "evidence", "reason_or_limit"]
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(fields)
        writer.writerows(STATUS_ROWS)
    return out


def build_comparison() -> tuple[Path, dict[str, str], int]:
    rows = []
    assignee = REV / "assignee_2016"
    d = pd.read_csv(assignee / "CROSS_METHOD_CORRELATIONS.csv")
    for r in d.to_dict("records"):
        rows.append({"network": "2016_assignee_binary", "comparison_type": "pairwise_correlation",
                     "metric_a": r["a"], "metric_b": r["b"], "n": int(r["n"]),
                     "pearson": r["pearson"], "spearman": r["spearman"], "kendall_tau_b": r["kendall_tau_b"],
                     "fraction": "", "top_k_jaccard": "", "notes": r["population"]})
    d = pd.read_csv(assignee / "TOP_K_OVERLAP_MATRIX.csv")
    for r in d.to_dict("records"):
        rows.append({"network": "2016_assignee_binary", "comparison_type": "top_k_overlap",
                     "metric_a": r["a"], "metric_b": r["b"], "n": int(r["n"]),
                     "pearson": "", "spearman": "", "kendall_tau_b": "", "fraction": r["percent"],
                     "top_k_jaccard": r["jaccard"], "notes": r["direction"]})
    d = pd.read_csv(REV / "cpc_pair_quality" / "CPC_GROUP_PAIRWISE_COMPARISON_20261204.csv")
    for r in d.to_dict("records"):
        rows.append({"network": "2016_CPC_subgroup_binary", "comparison_type": "pairwise_correlation",
                     "metric_a": r["metric_a"], "metric_b": r["metric_b"], "n": int(r["n_pairwise_valid"]),
                     "pearson": r["pearson"], "spearman": r["spearman"], "kendall_tau_b": "",
                     "fraction": "", "top_k_jaccard": "", "notes": r["interpretation"]})
    d = pd.read_csv(REV / "cpc_pair_quality" / "CPC_GROUP_TOP_K_OVERLAP_20261204.csv")
    for r in d.to_dict("records"):
        rows.append({"network": "2016_CPC_subgroup_binary", "comparison_type": "top_k_overlap",
                     "metric_a": r["metric_a"], "metric_b": r["metric_b"], "n": int(r["n_pairwise_valid"]),
                     "pearson": "", "spearman": "", "kendall_tau_b": "", "fraction": r["fraction"],
                     "top_k_jaccard": r["jaccard_exact_k"], "notes": r["tie_rule"]})
    weighted = pd.read_csv(REV / "projection_bias" / "BINARY_WEIGHTED_COMPARISON.csv")
    for r in weighted.to_dict("records"):
        rows.append({"network": "2016_assignee_projection_weight_sensitivity", "comparison_type": "binary_vs_weighted",
                     "metric_a": "binary_" + r["metric"], "metric_b": r["variant"] + "_" + r["metric"],
                     "n": int(r["n"]), "pearson": r["pearson"], "spearman": r["spearman"],
                     "kendall_tau_b": "", "fraction": "", "top_k_jaccard": "",
                     "notes": "count or fractional per-patent weight variant"})
    cpc_weighted_path = REV / "cpc" / "subclass_weighted" / "CPC_SUBCLASS_WEIGHTED_VS_BINARY.csv"
    cpc_weighted = pd.read_csv(cpc_weighted_path)
    for r in cpc_weighted.to_dict("records"):
        rows.append({"network": "2016_CPC_subclass_" + r["variant"], "comparison_type": "binary_vs_weighted",
                     "metric_a": "binary_" + r["metric"], "metric_b": r["variant"] + "_" + r["metric"],
                     "n": int(r["n"]), "pearson": r["pearson_vs_binary"], "spearman": r["spearman_vs_binary"],
                     "kendall_tau_b": "", "fraction": "", "top_k_jaccard": "",
                     "notes": "CPC subclass symbols; classification topology only; do not interpret as actor brokerage"})
    cpc_topk = pd.read_csv(REV / "cpc" / "subclass_weighted" / "CPC_SUBCLASS_WEIGHTED_TOP_K_OVERLAP.csv")
    for r in cpc_topk.to_dict("records"):
        rows.append({"network": "2016_CPC_subclass_" + r["variant"], "comparison_type": "top_k_overlap",
                     "metric_a": "binary_" + r["metric"], "metric_b": r["variant"] + "_" + r["metric"],
                     "n": int(r["n"]), "pearson": "", "spearman": "", "kendall_tau_b": "",
                     "fraction": r["fraction"], "top_k_jaccard": r["jaccard_exact_k"],
                     "notes": f"k={r['k_each']}; overlap={r['overlap_count']}; {r['tie_rule']}; CPC symbols only"})
    js7_compare = pd.read_csv(REV / "cpc" / "subclass_js7" / "JS7_BINARY_VS_WEIGHTED_COMPARISON.csv")
    for r in js7_compare.to_dict("records"):
        rows.append({"network": "2016_CPC_subclass_JS7_" + r["variant"], "comparison_type": "binary_vs_weighted_JS_term",
                     "metric_a": "binary_" + r["metric"], "metric_b": r["variant"] + "_" + r["metric"],
                     "n": int(r["n"]), "pearson": r["pearson_binary_vs_weighted"],
                     "spearman": r["spearman_binary_vs_weighted"], "kendall_tau_b": "",
                     "fraction": "", "top_k_jaccard": "",
                     "notes": "decomposition component, not an independent SH score; " + r["correlation_status"] + "; CPC symbols only"})
    native_receipt = json.loads((REV / "native_two_mode" / "NATIVE_TWO_MODE_RECEIPT.json").read_text(encoding="utf-8"))
    rows.append({"network": "2016_assignee_native_vs_projection", "comparison_type": "native_vs_projection",
                 "metric_a": "native_BC18_effective_size", "metric_b": "projected_binary_effective_size",
                 "n": native_receipt["projection_comparison"]["n"], "pearson": "",
                 "spearman": native_receipt["projection_comparison"]["spearman"], "kendall_tau_b": "",
                 "fraction": "", "top_k_jaccard": "",
                 "notes": f"{native_receipt['projection_comparison']['unequal_ES_nodes']} unequal node scores"})
    out = REV / "04_ALL_METRIC_COMPARISON.csv"
    cols = ["network", "comparison_type", "metric_a", "metric_b", "n", "pearson", "spearman", "kendall_tau_b", "fraction", "top_k_jaccard", "notes"]
    pd.DataFrame(rows, columns=cols).to_csv(out, index=False, encoding="utf-8-sig")
    inputs = {
        "assignee_correlations": sha(assignee / "CROSS_METHOD_CORRELATIONS.csv"),
        "assignee_topk": sha(assignee / "TOP_K_OVERLAP_MATRIX.csv"),
        "CPC_comparison_receipt": sha(REV / "cpc_pair_quality" / "CPC_GROUP_COMPARISON_RECEIPT_20261204.json"),
        "weight_comparison_receipt": sha(REV / "projection_bias" / "PROJECTION_BIAS_RECEIPT.json"),
        "native_two_mode_receipt": sha(REV / "native_two_mode" / "NATIVE_TWO_MODE_RECEIPT.json"),
        "CPC_subclass_weighted_receipt": sha(REV / "cpc" / "subclass_weighted" / "CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json"),
        "CPC_subclass_weighted_topk": sha(REV / "cpc" / "subclass_weighted" / "CPC_SUBCLASS_WEIGHTED_TOP_K_OVERLAP.csv"),
        "CPC_subclass_JS7_receipt": sha(REV / "cpc" / "subclass_js7" / "JS7_CPC_SUBCLASS_RECEIPT_V2.json"),
        "CPC_subclass_JS7_comparison": sha(REV / "cpc" / "subclass_js7" / "JS7_BINARY_VS_WEIGHTED_COMPARISON.csv"),
    }
    return out, inputs, len(rows)


def main() -> None:
    status_path = build_status()
    comparison_path, inputs, rows = build_comparison()
    receipt = {
        "status": "PASS_CURRENT_2016_STATUS_AND_AVAILABLE_COMPARISON_CATALOG",
        "date_local": "2026-12-04",
        "status_rows": len(STATUS_ROWS),
        "comparison_rows": rows,
        "outputs": {status_path.name: sha(status_path), comparison_path.name: sha(comparison_path)},
        "input_hashes": inputs,
        "interpretation": "Coverage ledger includes uncomputed/blocked statuses; comparison CSV includes only observed existing numeric comparisons and does not imply complete benchmark coverage.",
        "script_sha256": sha(Path(__file__)),
    }
    (REV / "STATUS_AND_COMPARISON_CATALOG_RECEIPT_20261204.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
