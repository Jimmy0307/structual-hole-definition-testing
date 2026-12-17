"""Read-only SHB V4 measurement-disagreement analysis.

All source files are opened read-only. All mutable state and outputs are confined
to the additive v4_disagreement sidecar.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import itertools
import json
import math
import multiprocessing as mp
import os
import re
import sqlite3
import shutil
import sys
import threading
import time
import traceback
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import psutil
import pyarrow.parquet as pq
from scipy.stats import kendalltau

from v4_core import best_ranks, compare_scores, exact_pair_counts


ROOT = Path(r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203\implementation_inventory_20261204\offline_engineering_20261207\offline_supervisor_20261208")
DATA_ROOT = Path(r"C:\NTUST_PAPER")
V4 = Path(__file__).resolve().parent.parent
QUEUE = ROOT / "evidence" / "UPDATED_RUN_QUEUE_OFFLINE_20261213T071244538800Z_13809.csv"
QUEUE_RECEIPT = QUEUE.with_name(QUEUE.stem + "_RECEIPT.json")
POSTRUN = ROOT / "p4_report" / "postrun_v3_4" / "P4_POSTRUN_VERDICT_V3_4_1.json"
ACCEPTED_LEDGER = ROOT / "p4_report" / "postrun_v3_4" / "ACCEPTED_INCREMENT_LEDGER_P0_TO_V3_4_1.csv"
V2 = ROOT / "p4_r11" / "coverage_compare" / "v2"
CELL_INVENTORY = V2 / "COMPARISON_CELL_INVENTORY_V2.csv"
METHOD_MAPPING = V2 / "METHOD_OUTPUT_COLUMN_MAPPING_V2.csv"
PAIRWISE_V2 = V2 / "COMPARISON_PAIRWISE_LONG_V2.csv"
V2_MANIFEST = V2 / "FROZEN_COMPARISON_V2_MANIFEST.json"
METHOD_LEDGER = Path(r"C:\Users\user\Documents\ChatGPT\千篇論文研究\reports\METHOD_AUDIT_LEDGER_20261213.csv")
HANDOFF_REPORT = Path(r"C:\Users\user\Documents\ChatGPT\千篇論文研究\reports\SHB_READ_ONLY_AUDIT_20261213_ZH.md")
AUDIT_ROOT = Path(r"C:\Users\user\Documents\ChatGPT\千篇論文研究\codex_runs\SHB_20261214")
AUDIT_MANIFEST = AUDIT_ROOT / "SHB_STATUS_AUDIT_MANIFEST_20261214.json"
AUDIT_SUMMARY = AUDIT_ROOT / "SHB_STATUS_AUDIT_SUMMARY_20261214.json"
EFFECTIVE_STATUS_ACCOUNT = AUDIT_ROOT / "SHB_EFFECTIVE_STATUS_ACCOUNT_20261214.csv"
M1_METHOD_MATRIX = AUDIT_ROOT / "SHB_M1_METHOD_STATUS_20261214.csv"
DEVELOPMENT_BASELINE = V4 / "V4_DEVELOPMENT_BASELINE.json"
METHOD_REGISTRY = ROOT.parents[1] / "closure_20261207_data_preflight" / "ALGORITHM_REGISTRY_88_DATA_PREFLIGHT_20261207.csv"
FINAL_CONTRACT = ROOT.parents[2] / "01_FINAL_MEASUREMENT_CONTRACT.md"
REUSE_LEDGER = ROOT.parents[0] / "official_data_intake_20261207" / "REUSE_RECEIPT_REAUDIT_275_20261207.csv"
NETWORK_MANIFEST_FILES = sorted((ROOT / "networks").glob("NETWORK_MANIFEST*.csv"))
DENSITY_CONTROL_SOURCES = [ROOT / "methods" / "density.py", ROOT / "methods" / "_p4_descbetw_common.py"]
PROJECTION_LAYERS = {"assignee_projection", "inventor_projection", "CPC_group_projection", "CPC_subclass_projection"}
ALLOWED_CROSS_WEIGHT = {"binary", "count", "fractional"}
EXPECTED_QUEUE_SHA = "fc59fa72082433f51a431561b6154e98c13a9ad9b3704a2f32bce61529898e74"
MAX_GROUP_RSS = 4 * 1024**3
MIN_AVAILABLE_RAM = 8 * 1024**3
MAX_UNIT_WALL_SECONDS = 1800
TOP_FRACTION = 0.10
NEAR_RHO = 0.95
NEAR_TAU = 0.90
NEAR_TOP_JACCARD = 0.80
CASEBOOK_PER_PAIR = 20
CASEBOOK_SAMPLE_PER_DEGREE_QUINTILE = 250
FALLACY_SCAN_ITEMS = [
    {"risk": "Simpson's paradox", "control": "Keep network layer, method pair, window class, and weight contract stratified; report aggregation as descriptive only.", "residual": "Cross-stratum summaries can still conceal heterogeneity."},
    {"risk": "Ecological fallacy", "control": "Separate queue-cell selection summaries from node-level score comparisons.", "residual": "Cell composition says nothing directly about node outcomes."},
    {"risk": "Berkson/collider bias", "control": "Treat Accepted as selected by heterogeneous gates; do not conditionally infer causal relations.", "residual": "Gate selection may induce associations among included cells."},
    {"risk": "Base-rate neglect", "control": "Publish explicit Accepted plus effective-Blocked denominators and keep Reuse/N-A/sidecars separate.", "residual": "Stratum rates depend on the frozen queue's composition."},
    {"risk": "Regression to the mean", "control": "Describe year-to-year and window summaries without claiming a trend from selected repeated windows.", "residual": "No inferential time-series model is used."},
    {"risk": "Survivorship/selection bias", "control": "Report Accepted/Blocked composition and state that blocked cells lack node outcomes.", "residual": "Outcome-bias direction and missing-at-random status are unidentified."},
    {"risk": "Look-elsewhere/multiple comparisons", "control": "Report pairwise results descriptively without significance tests; retain the user-named B27J/G02C check as a case study.", "residual": "Many comparisons can still invite selective emphasis."},
    {"risk": "Garden of forking paths", "control": "Bind comparison strata, directions, tie handling, and temporal roles in the V4 contract.", "residual": "Exploratory interpretation remains post hoc."},
    {"risk": "Correlation is not causation", "control": "Use association language only; make no causal claim.", "residual": "Unmeasured confounding is outside this analysis."},
    {"risk": "Reverse causality", "control": "Do not assign causal direction to cross-sectional metric associations.", "residual": "Temporal precedence is not identified by these comparisons."},
    {"risk": "Dependence from overlapping windows/nodes", "control": "Mark rolling and pooled windows as dependent sensitivity analyses and avoid treating them as independent samples.", "residual": "No independent-sample uncertainty estimate is claimed."},
]
SOURCE_FILES = [QUEUE, QUEUE_RECEIPT, POSTRUN, ACCEPTED_LEDGER, CELL_INVENTORY,
                METHOD_MAPPING, PAIRWISE_V2, V2_MANIFEST, METHOD_LEDGER,
                HANDOFF_REPORT, METHOD_REGISTRY, FINAL_CONTRACT, REUSE_LEDGER,
                *NETWORK_MANIFEST_FILES, *DENSITY_CONTROL_SOURCES,
                AUDIT_MANIFEST, AUDIT_SUMMARY, EFFECTIVE_STATUS_ACCOUNT,
                M1_METHOD_MATRIX, DEVELOPMENT_BASELINE]
OUTPUT_KINDS = {
    "agreement": "V4_MEASUREMENT_AGREEMENT.csv",
    "casebook": "V4_RANKING_REVERSAL_CASEBOOK.csv",
    "degree": "V4_DEGREE_SENSITIVITY.csv",
    "network": "V4_NETWORK_DEPENDENCE.csv",
}
OUTPUT_SCHEMA_COLUMNS = {
    "V4_MEASUREMENT_AGREEMENT.csv": [
        "comparison_id", "grain", "network_layer", "window_id", "window_class", "cohort_fingerprint_sha256",
        "weight_stratum", "network_fingerprint_a", "network_fingerprint_b", "weight_a", "weight_b",
        "queue_id_a", "queue_id_b", "method_a", "method_b", "family_a", "family_b", "family_relation",
        "category_a", "category_b", "score_column_a", "score_column_b", "orientation_a", "orientation_b",
        "n_nodes_a", "n_nodes_b", "n_node_ids_shared", "n_common_defined", "n_null_a_on_shared",
        "n_null_b_on_shared", "n_null_either_on_shared", "spearman_rho_best1", "kendall_tau_b_best1",
        "concordant_pairs", "discordant_pairs", "comparable_pairs", "reversal_frequency", "reversal_rate_all_pairs",
        "mean_abs_percentile_rank_gap", "median_abs_percentile_rank_gap", "top_decile_n_a", "top_decile_pct_a",
        "top_decile_n_b", "top_decile_pct_b", "top_decile_jaccard", "empirical_near_rank_agreement",
        "mathematical_equivalence", "definitional_relation_source", "multiple_comparison_note",
    ],
    "V4_RANKING_REVERSAL_CASEBOOK.csv": [
        "comparison_id", "queue_id_a", "queue_id_b", "method_a", "method_b", "network_layer", "window_id",
        "network_fingerprint_a", "network_fingerprint_b", "node_id", "score_a", "score_b", "rank_a_best1",
        "rank_b_best1", "percentile_rank_gap", "reversal_partner_count", "casebook_scope", "casebook_sampling_rule",
        "casebook_sample_n", "degree_at_node", "degree_missing", "named_target",
    ],
    "V4_DEGREE_SENSITIVITY.csv": [
        "queue_id", "method_id", "family_id", "method_category", "network_layer", "window_id", "window_class",
        "network_fingerprint_sha256", "cohort_fingerprint_sha256", "weight_contract", "score_direction",
        "score_column", "n_defined_score_degree", "degree_aligned_spearman",
    ],
    "V4_NETWORK_DEPENDENCE.csv": [
        "comparison_id", "network_layer", "window_id", "window_class", "weight_stratum", "network_fingerprint_a",
        "network_fingerprint_b", "method_a", "method_b", "degree_aligned_spearman_a", "degree_aligned_spearman_b",
        "family_relation", "spearman_rho_best1", "kendall_tau_b_best1", "reversal_frequency",
        "mean_abs_percentile_rank_gap", "node_universe_n", "mean_degree", "median_degree", "isolate_n",
        "isolate_share", "edge_count_from_network_manifest", "global_graph_density_from_network_manifest",
        "local_density_mean", "local_density_status", "graph_type", "degree_defined_n", "defined_share",
        "global_clustering", "community_modularity", "clustering_community_status",
    ],
}
MAX_CRASH_RECOVERIES = 1
MAX_RESOURCE_RESUMES = 1


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    _replace_with_bounded_retry(tmp, path)


def _replace_with_bounded_retry(source: Path, destination: Path, *, max_attempts: int = 4,
                                initial_delay_seconds: float = 0.05) -> int:
    """Retry only transient destination locks, with a fixed attempt cap."""
    for attempt in range(1, max_attempts + 1):
        try:
            os.replace(source, destination)
            return attempt
        except PermissionError:
            if attempt >= max_attempts:
                raise
            time.sleep(initial_delay_seconds * (2 ** (attempt - 1)))
    raise AssertionError("bounded replace loop exited unexpectedly")


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _r12_manifest_is_repeatable(manifest: dict[str, Any]) -> bool:
    """Use the frozen R12 manifest's actual repeatability field; do not alias it."""
    expected_status = "FROZEN_EXPLORATORY_COMPARISON_VERSION (descriptive; staging evidence; not BENCHMARK_COMPLETE)"
    return manifest.get("status") == expected_status and manifest.get("rerun_identical") is True


def _verify_frozen_audit_baseline() -> dict[str, Any]:
    if not all(path.is_file() for path in (AUDIT_MANIFEST, AUDIT_SUMMARY, EFFECTIVE_STATUS_ACCOUNT, M1_METHOD_MATRIX)):
        raise RuntimeError("frozen SHB_20261214 audit inputs are incomplete")
    manifest = json.loads(AUDIT_MANIFEST.read_text(encoding="utf-8"))
    summary = json.loads(AUDIT_SUMMARY.read_text(encoding="utf-8"))
    snapshot = summary.get("canonical_snapshot", {})
    if snapshot.get("sha256") != EXPECTED_QUEUE_SHA or snapshot.get("row_count") != 13809:
        raise RuntimeError("frozen SHB_20261214 audit summary does not bind the canonical Queue snapshot")
    counts = snapshot.get("snapshot_status_counts", {})
    if counts.get("ACCEPTED_PRODUCTION_RESULT") != 2632 or counts.get("REUSE_ACCEPTED") != 275 or counts.get("BLOCKED") != 8927:
        raise RuntimeError("frozen SHB_20261214 raw status counts differ from the accepted baseline")
    effective = summary.get("effective_status_counts", {})
    expected_effective = {"ACCEPTED_PRODUCTION_RESULT": 2632, "REUSE_ACCEPTED": 275, "BLOCKED": 7781,
                          "NOT_APPLICABLE": 1975, "NOT_APPLICABLE_DOMAIN": 850,
                          "ACCEPTED_VIA_EXTENSION": 271, "EQUIVALENCE_SIDECAR": 25}
    if {key: effective.get(key, 0) for key in expected_effective} != expected_effective:
        raise RuntimeError("frozen SHB_20261214 effective status counts differ from the accepted baseline")
    outputs = manifest.get("outputs", {})
    if not outputs:
        raise RuntimeError("frozen SHB_20261214 output manifest is empty")
    for name, item in outputs.items():
        path = Path(item.get("path", ""))
        if not path.is_file() or path.stat().st_size != int(item.get("size_bytes", -1)) or sha256(path) != item.get("sha256"):
            raise RuntimeError(f"frozen SHB_20261214 audit output hash mismatch: {name}")
    return {"manifest_sha256": sha256(AUDIT_MANIFEST), "summary_sha256": sha256(AUDIT_SUMMARY),
            "queue_sha256": snapshot["sha256"], "effective_counts": effective,
            "verified_outputs": len(outputs)}


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if columns is None:
        columns = list(rows[0]) if rows else []
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _csv_value(row.get(k)) for k in columns})
    os.replace(tmp, path)


def _csv_value(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return "" if not np.isfinite(value) else float(value)
    if isinstance(value, (list, tuple, set)):
        return "|".join(map(str, value))
    return value


def contract_payload() -> dict[str, Any]:
    source_hashes = {str(p): sha256(p) for p in SOURCE_FILES}
    if source_hashes[str(QUEUE)] != EXPECTED_QUEUE_SHA:
        raise RuntimeError("canonical queue SHA does not match the V3.4.1 handoff receipt")
    return {
        "schema": "shb-v4-analysis-contract/2",
        "canonical_baseline": {
            "root": str(ROOT), "queue": str(QUEUE), "queue_sha256": EXPECTED_QUEUE_SHA,
            "accepted_production": 2632, "historical_reuse": 275,
            "raw_blocked": 8927, "raw_not_applicable": 1975,
            "effective_blocked": 7781, "benchmark_status": "BENCHMARK_PARTIAL_WITH_BLOCKERS",
            "frozen_audit_manifest_sha256": source_hashes[str(AUDIT_MANIFEST)],
            "frozen_effective_status_account_sha256": source_hashes[str(EFFECTIVE_STATUS_ACCOUNT)],
        },
        "source_sha256": source_hashes,
        "code_sha256": {str(p): sha256(p) for p in [
            Path(__file__), Path(__file__).with_name("v4_core.py"),
            Path(__file__).with_name("v4_runner.py"), Path(__file__).with_name("v4_test_harness.py"),
            Path(__file__).with_name("v4_r2_recovery.py"),
            V4 / "launch_v4.ps1", V4 / "tests" / "__init__.py",
            V4 / "tests" / "test_v4_core.py", V4 / "tests" / "test_v4_pipeline_state.py",
            V4 / "tests" / "test_v4_r2_recovery.py",
        ] if p.exists()},
        "comparison_contract": {
            "unit": "node-level native output only; dyadic/edge outputs excluded from node ranking",
            "primary_scope": "same cohort, canonical layer, window, and exact network fingerprint",
            "cross_weight_scope": "projection layers only; binary/count/fractional positive co-occurrence variants; same cohort/window; common node IDs; label separately",
            "score_direction": "only frozen R12 mapping or explicit registry output contract; unresolved direction is excluded and reported",
            "ties": "average ranks; raw values retained; inclusive top-decile cut includes all exact cutoff ties",
            "undefined": "null/non-finite values excluded pairwise; count and report missingness; never recode undefined as zero",
            "mathematical_equivalence": "only source-documented definitional relation; high rank agreement is empirical near-agreement only",
            "empirical_near_agreement_thresholds": {"spearman_rho_min": NEAR_RHO, "kendall_tau_b_min": NEAR_TAU, "top_decile_jaccard_min": NEAR_TOP_JACCARD, "minimum_common_nodes": 30},
            "kendall": "SciPy compiled O(n log n) tau-b; exact integer discordance reconstructed from tie counts; validated against Fenwick oracle",
            "casebook": {"full_exact_max_nodes": 5000, "large_unit_sample": "five degree quintiles; 250 nodes per quintile; stable SHA-256 ordering, seed V4_CASEBOOK_20261214_1", "max_rows_per_pair": CASEBOOK_PER_PAIR},
            "window_roles": {"annual_2016_2025": "primary", "rolling3_rolling5_pooled": "sensitivity; overlapping windows are dependent"},
            "selection_bias": "cell-level accepted-vs-effective-blocked composition; reuse, N/A, extension, and equivalence are separate; no inverse-probability correction without a validated inclusion model",
            "clustering_and_community": "NEEDS_RESEARCH_REVIEW unless an existing validated graph statistic and exact community contract are present; never impute unavailable values",
            "inference": "descriptive; no causal claims or multiple-comparison significance tests",
        },
        "resource_contract": {"concurrency": 1, "target_peak_rss_bytes_per_unit": MAX_GROUP_RSS,
                              "minimum_available_ram_bytes_before_new_unit": MIN_AVAILABLE_RAM,
                              "maximum_wall_seconds_per_unit": MAX_UNIT_WALL_SECONDS,
        "retry_policy": "one bounded crash recovery and one bounded resource resume; hard failures stay blocked; verified completed units are immutable"},
        "read_only_sources": True,
        "outputs_excluded_from_original_accepted_cells": True,
    }


def init_contract() -> dict[str, Any]:
    path = V4 / "config" / "V4_ANALYSIS_CONTRACT.json"
    candidate = contract_payload()
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if existing != candidate:
            raise RuntimeError("frozen V4 contract/source hashes changed; create a new additive run version")
        return existing
    write_json(path, candidate)
    return candidate


def window_class(window: str) -> str:
    value = window.lower()
    if re.fullmatch(r"(?:year_)?20\d\d", value):
        return "ANNUAL"
    if value.startswith("rolling3"):
        return "ROLLING3"
    if value.startswith("rolling5"):
        return "ROLLING5"
    if value.startswith("pooled"):
        return "POOLED"
    return "OTHER"


def _receipt_network_fields(receipt: dict[str, Any], fallback: dict[str, str]) -> tuple[str, str, str, str, str]:
    binding = receipt.get("network_binding") or {}
    nfp = receipt.get("network_fingerprint_sha256") or binding.get("network_fingerprint_sha256") or fallback.get("network_fp", "")
    cfp = receipt.get("cohort_fingerprint_sha256") or (receipt.get("cohort_binding") or {}).get("cohort_fingerprint_sha256") or fallback.get("cohort_fp", "")
    layer = receipt.get("network_layer") or binding.get("network_layer") or fallback.get("network_layer", "")
    window = receipt.get("window_id") or fallback.get("window_id", "")
    graph_type = binding.get("graph_type", "")
    if not graph_type:
        for item in receipt.get("attached_domain_inputs", []):
            p = Path(item.get("path", ""))
            if p.name == "NETWORK_RECEIPT.json" and p.exists():
                try:
                    graph_type = json.loads(p.read_text(encoding="utf-8")).get("graph_type", "")
                    break
                except (OSError, json.JSONDecodeError):
                    pass
    return str(nfp), str(cfp), str(layer), str(window), str(graph_type)


def _primary_output(receipt: dict[str, Any]) -> dict[str, Any] | None:
    outputs = receipt.get("accepted_outputs", [])
    priority = {"result_parquet": 0, "rows_jsonl_gz": 1, "result_jsonl": 2, "result_jsonl_gz": 3}
    candidates = [o for o in outputs if o.get("kind") in priority]
    return sorted(candidates, key=lambda o: priority[o.get("kind")])[0] if candidates else None


def _schema(path: Path) -> tuple[list[str], int]:
    if path.suffix.lower() == ".parquet":
        pf = pq.ParquetFile(path)
        return list(pf.schema_arrow.names), int(pf.metadata.num_rows)
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as stream:
        first = stream.readline()
    obj = json.loads(first) if first else {}
    return list(obj), -1


def _mapping_tables() -> tuple[dict[str, dict[str, str]], dict[str, dict[str, str]], dict[str, dict[str, str]], dict[tuple[str, str], str]]:
    mappings = {r["method_id"]: r for r in read_csv(METHOD_MAPPING)}
    ledger = {r["method_id"]: r for r in read_csv(METHOD_LEDGER)}
    registry = {r["method_id"]: r for r in read_csv(METHOD_REGISTRY)}
    # This one explicit extension is supported by the frozen registry's native output contract.
    if "constraint_directed_symmetrized" in registry:
        mappings["constraint_directed_symmetrized"] = {
            "method_id": "constraint_directed_symmetrized", "grain": "node",
            "representative_column_offline_or_sidecar": "constraint", "native_orientation": "INVERSE",
            "orientation_source": "ALGORITHM_REGISTRY_88 native_output_contract: raw Burt constraint on S=A+A.T",
            "orientation_verification": "EXPLICIT_NATIVE_CONTRACT; construct-specific; not generalized to other measures",
            "weight_use": "binary",
        }
    relations: dict[tuple[str, str], str] = {}
    for row in read_csv(PAIRWISE_V2):
        relation = (row.get("documented_definitional_relation") or "").strip()
        if relation:
            key = tuple(sorted((row.get("method_a", ""), row.get("method_b", ""))))
            relations[key] = relation
    return mappings, ledger, registry, relations


def _network_manifest_maps() -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    mapping: dict[str, str] = {}
    stats: dict[str, dict[str, str]] = {}
    for path in ROOT.glob("networks/NETWORK_MANIFEST*.csv"):
        for row in read_csv(path):
            layer = row.get("network_layer", "")
            base = row.get("receipt_network_layer") or layer
            if layer:
                mapping[layer] = base
            nfp = row.get("network_fingerprint_sha256", "")
            if nfp:
                stats[nfp] = row
    return mapping, stats


def load_verified_preflight_manifest() -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Reuse a passing P0 receipt without re-hashing every multi-GiB result file.

    Small canonical sources are re-hashed here. Each production receipt/result is
    re-hashed immediately before its pilot or analysis unit consumes it.
    """
    init_contract()
    receipt_path = V4 / "V4_PREFLIGHT_RECEIPT.json"
    input_path = V4 / "V4_INPUT_MANIFEST.csv"
    source_path = V4 / "V4_SOURCE_MANIFEST.csv"
    dependency_path = V4 / "V4_DEPENDENCY_MANIFEST.csv"
    dependency_refs_path = V4 / "V4_DEPENDENCY_REFERENCES.csv"
    if not all(p.exists() for p in (receipt_path, input_path, source_path, dependency_path, dependency_refs_path)):
        raise RuntimeError("verified V4 preflight artifacts are missing; run preflight first")
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("status") != "PASS" or receipt.get("queue_sha256") != EXPECTED_QUEUE_SHA:
        raise RuntimeError("V4 preflight receipt is not PASS for the canonical queue")
    if sha256(input_path) != receipt.get("input_manifest_sha256"):
        raise RuntimeError("V4 input manifest hash differs from the passing preflight receipt")
    if sha256(source_path) != receipt.get("source_manifest_sha256"):
        raise RuntimeError("V4 source manifest hash differs from the passing preflight receipt")
    if sha256(dependency_path) != receipt.get("dependency_manifest_sha256"):
        raise RuntimeError("V4 dependency manifest hash differs from the passing preflight receipt")
    if sha256(dependency_refs_path) != receipt.get("dependency_references_sha256"):
        raise RuntimeError("V4 dependency reference hash differs from the passing preflight receipt")
    source_rows = read_csv(source_path)
    expected = {str(p): p for p in SOURCE_FILES}
    if {r.get("path", "") for r in source_rows} != set(expected):
        raise RuntimeError("V4 source manifest paths do not match the frozen source contract")
    for row in source_rows:
        path = expected[row["path"]]
        if not path.is_file() or sha256(path) != row.get("sha256"):
            raise RuntimeError(f"canonical source changed after preflight: {path}")
    dependencies = read_csv(dependency_path)
    if len(dependencies) != receipt.get("domain_dependency_files_hashed"):
        raise RuntimeError("V4 dependency manifest count differs from preflight receipt")
    for row in dependencies:
        path = Path(row["path"])
        if path.suffix.lower() in {".json", ".csv"}:
            if not path.is_file() or sha256(path) != row.get("actual_sha256"):
                raise RuntimeError(f"small provenance dependency changed after preflight: {path}")
    records = read_csv(input_path)
    accepted = [r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"]
    reuse = [r for r in records if r.get("status") == "REUSE_ACCEPTED"]
    if len(accepted) != 2632 or len(reuse) != 275:
        raise RuntimeError("cached V4 input manifest does not reconcile Accepted and Reuse counts")
    if any(r.get("data_integrity_status") != "PASS" for r in accepted):
        raise RuntimeError("cached V4 input manifest contains an accepted-result integrity failure")
    return records, receipt


def _verify_record_bound_files(record: dict[str, Any]) -> None:
    """Recheck the accepted receipt and primary result immediately before use."""
    receipt_path = Path(record["receipt_path"])
    result_path = Path(record["result_path"])
    if not receipt_path.is_file() or sha256(receipt_path) != record.get("receipt_sha256_actual"):
        raise RuntimeError(f"accepted receipt changed after preflight: {record.get('queue_id')}")
    if not result_path.is_file() or sha256(result_path) != record.get("result_sha256_actual"):
        raise RuntimeError(f"accepted result changed after preflight: {record.get('queue_id')}")


def build_input_manifest() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    contract = init_contract()
    frozen_audit = _verify_frozen_audit_baseline()
    # Re-check canonical sources and frozen source hashes before touching result rows.
    for path_text, expected in contract["source_sha256"].items():
        if sha256(Path(path_text)) != expected:
            raise RuntimeError(f"source hash changed after V4 contract freeze: {path_text}")
    qreceipt = json.loads(QUEUE_RECEIPT.read_text(encoding="utf-8"))
    if qreceipt.get("snapshot_sha256") != EXPECTED_QUEUE_SHA or qreceipt.get("source_queue_modified") is not False:
        raise RuntimeError("Queue snapshot receipt failed canonical integrity checks")
    verdict = json.loads(POSTRUN.read_text(encoding="utf-8"))
    if verdict.get("verdict") != "PASS" or verdict.get("benchmark_complete_claimed") is not False:
        raise RuntimeError("V3.4.1 post-run verdict is not the expected audited partial baseline")
    if verdict["checks"]["7_coverage_three_denominators"]["raw_total"].get("ACCEPTED_PRODUCTION_RESULT") != 2632:
        raise RuntimeError("V3.4.1 verdict accepted count mismatch")
    if verdict["checks"]["7_coverage_three_denominators"]["effective_total"].get("BLOCKED") != 7781:
        raise RuntimeError("V3.4.1 effective blocked count mismatch")
    v2_manifest = json.loads(V2_MANIFEST.read_text(encoding="utf-8"))
    if not _r12_manifest_is_repeatable(v2_manifest):
        raise RuntimeError("frozen R12 V2 source comparison manifest did not pass repeatability")

    queue_rows = read_csv(QUEUE)
    counts = Counter(r.get("status_after_offline", "") for r in queue_rows)
    expected_counts = {"ACCEPTED_PRODUCTION_RESULT": 2632, "REUSE_ACCEPTED": 275,
                       "BLOCKED": 8927, "NOT_APPLICABLE": 1975}
    if {k: counts.get(k, 0) for k in expected_counts} != expected_counts or len(queue_rows) != 13809:
        raise RuntimeError(f"canonical queue counts mismatch: {dict(counts)}")

    reuse_ids = {r["queue_id"] for r in queue_rows if r.get("status_after_offline") == "REUSE_ACCEPTED"}
    reuse_audit = read_csv(REUSE_LEDGER)
    audit_reuse_ids = {r["queue_id"] for r in reuse_audit}
    if len(reuse_audit) != 275 or reuse_ids != audit_reuse_ids:
        raise RuntimeError("275 historical reuse IDs do not reconcile exactly")
    if any(r.get("receipt_hash_match", "").lower() != "true" for r in reuse_audit):
        raise RuntimeError("historical reuse receipt re-audit contains a hash mismatch")

    legacy = {r["queue_id"]: r for r in read_csv(CELL_INVENTORY)}
    mappings, ledger, registry, _ = _mapping_tables()
    layer_map, network_stats = _network_manifest_maps()
    records: list[dict[str, Any]] = []
    problems: list[str] = []
    allowed_root = str(ROOT.parents[1]).casefold()
    dependency_specs: dict[str, dict[str, Any]] = {}
    dependency_refs: set[tuple[str, str, str, str]] = set()

    def register_dependency(cell_id: str, path_text: str, kind: str,
                            expected_sha: str = "", declared_bytes: Any = "") -> None:
        if not path_text:
            problems.append(f"{cell_id}:DOMAIN_DEPENDENCY_PATH_MISSING:{kind}")
            return
        path = Path(path_text)
        try:
            resolved = path.resolve()
            resolved.relative_to(DATA_ROOT.resolve())
        except (OSError, ValueError):
            problems.append(f"{cell_id}:DOMAIN_DEPENDENCY_OUTSIDE_NTUST_PAPER:{path_text}")
            return
        key = str(resolved)
        if not resolved.is_file():
            problems.append(f"{cell_id}:DOMAIN_DEPENDENCY_MISSING:{key}")
            return
        expected = str(expected_sha or "").lower()
        existing = dependency_specs.get(key)
        if existing and existing.get("declared_sha256") and expected and existing["declared_sha256"] != expected:
            problems.append(f"{cell_id}:DOMAIN_DEPENDENCY_DECLARED_HASH_CONFLICT:{key}")
        if not existing:
            dependency_specs[key] = {
                "path": key, "kind": kind, "declared_sha256": expected,
                "declared_bytes": str(declared_bytes or ""), "actual_bytes": resolved.stat().st_size,
            }
        else:
            kinds = set(existing["kind"].split("|")) | {kind}
            existing["kind"] = "|".join(sorted(kinds))
            if not existing.get("declared_sha256") and expected:
                existing["declared_sha256"] = expected
            if existing.get("declared_bytes") and declared_bytes and existing["declared_bytes"] != str(declared_bytes):
                problems.append(f"{cell_id}:DOMAIN_DEPENDENCY_DECLARED_SIZE_CONFLICT:{key}")
        dependency_refs.add((cell_id, key, kind, expected))

    for row in queue_rows:
        status = row.get("status_after_offline", "")
        if status == "REUSE_ACCEPTED":
            records.append({"queue_id": row["queue_id"], "status": status, "analysis_use": "EXCLUDED_HISTORICAL_REUSE_NOT_NEW_VINTAGE_BOUND"})
            continue
        if status != "ACCEPTED_PRODUCTION_RESULT":
            continue

        cell_id = row["queue_id"]
        prior = legacy.get(cell_id, {})
        receipt_text = row.get("offline_accepted_result_path") or row.get("p1_accepted_result_path") or prior.get("receipt_path", "")
        receipt_path = Path(receipt_text) if receipt_text else None
        expected_receipt_sha = (row.get("offline_accepted_result_sha256") or row.get("p1_accepted_result_sha256") or prior.get("receipt_sha256", "")).lower()
        result_path_text = ""
        expected_result_sha = ""
        output_kind = ""
        receipt: dict[str, Any] = {}
        receipt_sha_actual = ""
        result_sha_actual = ""
        schema: list[str] = []
        result_rows = -1
        error = ""
        if not receipt_path or not receipt_path.exists():
            error = "ACCEPTED_RECEIPT_PATH_MISSING"
        elif not str(receipt_path.resolve()).casefold().startswith(allowed_root):
            error = "RECEIPT_PATH_OUTSIDE_CANONICAL_RESEARCH_ROOT"
        else:
            receipt_sha_actual = sha256(receipt_path)
            if expected_receipt_sha and receipt_sha_actual != expected_receipt_sha:
                error = "ACCEPTED_RECEIPT_SHA_MISMATCH"
            try:
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                error = error or "ACCEPTED_RECEIPT_JSON_INVALID"
            if receipt:
                for item in receipt.get("attached_domain_inputs", []):
                    register_dependency(cell_id, str(item.get("path", "")), "ATTACHED_DOMAIN_INPUT",
                                        str(item.get("sha256", "")), item.get("bytes", ""))
                binding = receipt.get("network_binding") or {}
                if binding.get("receipt_path"):
                    register_dependency(cell_id, str(binding["receipt_path"]), "NETWORK_RECEIPT",
                                        str(binding.get("receipt_sha256", "")))
                cohort = receipt.get("cohort_binding") or {}
                if cohort.get("fingerprint_manifest_path"):
                    register_dependency(cell_id, str(cohort["fingerprint_manifest_path"]),
                                        "COHORT_FINGERPRINT_MANIFEST")
                if binding.get("release_binding_source"):
                    register_dependency(cell_id, str(binding["release_binding_source"]), "RELEASE_BINDING_SOURCE")
            output = _primary_output(receipt)
            if output:
                result_path_text = str(output.get("path", ""))
                expected_result_sha = str(output.get("sha256", "")).lower()
                output_kind = str(output.get("kind", ""))
            else:
                result_path_text = prior.get("result_path", "")
                expected_result_sha = (prior.get("result_sha256_expected") or prior.get("result_sha256") or "").lower()
                output_kind = prior.get("result_format", "")
            if not result_path_text:
                error = error or "ACCEPTED_PRIMARY_RESULT_PATH_MISSING"
            else:
                result_path = Path(result_path_text)
                if not result_path.exists():
                    error = error or "ACCEPTED_PRIMARY_RESULT_MISSING"
                elif not str(result_path.resolve()).casefold().startswith(allowed_root):
                    error = error or "RESULT_PATH_OUTSIDE_CANONICAL_RESEARCH_ROOT"
                else:
                    result_sha_actual = sha256(result_path)
                    if expected_result_sha and result_sha_actual != expected_result_sha:
                        error = error or "ACCEPTED_PRIMARY_RESULT_SHA_MISMATCH"
                    try:
                        schema, result_rows = _schema(result_path)
                    except Exception as exc:  # schema read is intentionally fail-closed per cell
                        error = error or f"RESULT_SCHEMA_READ_ERROR:{type(exc).__name__}"

        method = row.get("method_id", "")
        method_map = mappings.get(method, {})
        method_ledger = ledger.get(method, {})
        method_registry = registry.get(method, {})
        nfp, cfp, receipt_layer, receipt_window, graph_type = _receipt_network_fields(receipt, prior)
        raw_layer = row.get("network_layer") or receipt_layer or prior.get("network_layer", "")
        base_layer = layer_map.get(raw_layer, raw_layer)
        window = receipt_window or row.get("window", "") or prior.get("window_id", "")
        graph_stats = network_stats.get(nfp, {})
        score_column = method_map.get("representative_column_offline_or_sidecar", "")
        orientation = method_map.get("native_orientation", "UNRESOLVED")
        grain = method_map.get("grain", "UNMAPPED")
        schema_status = "PASS" if error == "" else "FAIL"
        if not error and method_map and grain == "node":
            if "node_id" not in schema or score_column not in schema:
                schema_status = "BLOCKED_SCORE_OR_NODE_COLUMN_NOT_IN_RESULT_SCHEMA"
        elif not error and method_map and grain != "node":
            schema_status = "EXCLUDED_NON_NODE_GRAIN"
        elif not method_map:
            schema_status = "BLOCKED_DIRECTION_OR_OUTPUT_MAPPING_UNRESOLVED"
        record = {
            "queue_id": cell_id, "status": status, "method_id": method,
            "family_id": method_ledger.get("family_id", ""), "family_name": method_ledger.get("family_name", ""),
            "method_category": method_ledger.get("category", "UNMAPPED"),
            "receipt_path": str(receipt_path or ""), "receipt_sha256_expected": expected_receipt_sha,
            "receipt_sha256_actual": receipt_sha_actual, "result_path": result_path_text,
            "result_sha256_expected": expected_result_sha, "result_sha256_actual": result_sha_actual,
            "result_kind": output_kind, "result_rows": result_rows,
            "result_schema_columns": "|".join(schema), "method_mapping_source": str(METHOD_MAPPING) if method in mappings else "UNMAPPED",
            "score_column": score_column, "score_direction": orientation, "direction_evidence": method_map.get("orientation_source", "UNRESOLVED"),
            "direction_evidence_status": method_map.get("orientation_verification", "NEEDS_RESEARCH_REVIEW"),
            "grain": grain, "network_layer": raw_layer, "canonical_layer": base_layer,
            "graph_type": graph_type, "window_id": window, "window_class": window_class(window),
            "network_fingerprint_sha256": nfp, "cohort_fingerprint_sha256": cfp,
            "graph_node_count": graph_stats.get("node_count", ""), "graph_edge_count": graph_stats.get("edge_count", ""),
            "graph_isolate_count": graph_stats.get("isolate_count", ""), "graph_max_degree": graph_stats.get("max_degree", ""),
            "weight_contract": method_map.get("weight_use", "UNRESOLVED"),
            "data_integrity_status": "PASS" if not error else "FAIL",
            "analysis_eligibility": schema_status,
            "error": error,
        }
        if error:
            problems.append(f"{cell_id}:{error}")
        records.append(record)

    accepted_records = [r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"]
    if len(accepted_records) != 2632:
        problems.append(f"accepted manifest row count {len(accepted_records)} != 2632")
    dependency_rows: list[dict[str, Any]] = []
    dependency_failures: list[str] = []
    for path_text, spec in sorted(dependency_specs.items()):
        path = Path(path_text)
        actual = sha256(path)
        declared = spec.get("declared_sha256", "")
        status = "PASS_DECLARED_HASH" if declared and actual == declared else (
            "FAIL_HASH_MISMATCH" if declared else "OBSERVED_HASH_ONLY_NO_DECLARED_HASH")
        if declared and actual != declared:
            dependency_failures.append(f"DOMAIN_DEPENDENCY_SHA_MISMATCH:{path_text}")
        declared_size = spec.get("declared_bytes", "")
        if declared_size and str(path.stat().st_size) != str(declared_size):
            status = "FAIL_DECLARED_SIZE_MISMATCH"
            dependency_failures.append(f"DOMAIN_DEPENDENCY_SIZE_MISMATCH:{path_text}")
        dependency_rows.append({**spec, "actual_sha256": actual, "verification_status": status})
    write_csv(V4 / "V4_DEPENDENCY_MANIFEST.csv", dependency_rows,
              ["path", "kind", "declared_sha256", "actual_sha256", "declared_bytes", "actual_bytes", "verification_status"])
    write_csv(V4 / "V4_DEPENDENCY_REFERENCES.csv", [
        {"queue_id": qid, "path": path, "dependency_kind": kind, "declared_sha256": expected}
        for qid, path, kind, expected in sorted(dependency_refs)
    ], ["queue_id", "path", "dependency_kind", "declared_sha256"])
    integrity_failures = [r for r in accepted_records if r.get("data_integrity_status") != "PASS"]
    integrity_failures.extend({"error": reason} for reason in dependency_failures)
    problems.extend(dependency_failures)
    summary = {
        "frozen_audit_baseline": frozen_audit,
        "queue_sha256": sha256(QUEUE), "queue_rows": len(queue_rows), "queue_status_counts": dict(counts),
        "accepted_rows_resolved": len(accepted_records), "reuse_rows_reconciled": len(reuse_ids),
        "reuse_receipt_audit_hash_matches": sum(r.get("receipt_hash_match", "").lower() == "true" for r in reuse_audit),
        "primary_result_files_hashed": sum(bool(r.get("result_sha256_actual")) for r in accepted_records),
        "domain_dependency_files_hashed": len(dependency_rows),
        "domain_dependency_references": len(dependency_refs),
        "domain_dependency_failures": len(dependency_failures),
        "data_integrity_failures": len(integrity_failures), "method_directions_mapped": sum(r.get("analysis_eligibility") == "PASS" and r.get("score_direction") in {"DIRECT", "INVERSE"} and r.get("grain") == "node" for r in accepted_records),
        "method_ids_with_accepted_results": len({r.get("method_id") for r in accepted_records}),
        "unresolved_or_non_node_cells": sum(r.get("analysis_eligibility") != "PASS" for r in accepted_records),
        "effective_blocked": verdict["checks"]["7_coverage_three_denominators"]["effective_total"]["BLOCKED"],
        "problems": problems,
    }
    if integrity_failures or problems:
        raise RuntimeError("V4 P0 input verification failed; see errors before analysis: " + "; ".join(problems[:10]))
    write_csv(V4 / "V4_INPUT_MANIFEST.csv", records)
    source_rows = [{"path": str(p), "bytes": p.stat().st_size, "sha256": sha256(p), "role": "CANONICAL_READ_ONLY_INPUT"} for p in SOURCE_FILES]
    write_csv(V4 / "V4_SOURCE_MANIFEST.csv", source_rows, ["path", "bytes", "sha256", "role"])
    receipt = {"schema": "shb-v4-p0-input-verification/1", "status": "PASS", "finished_utc": utc_now(), **summary,
               "input_manifest_sha256": sha256(V4 / "V4_INPUT_MANIFEST.csv"),
                "source_manifest_sha256": sha256(V4 / "V4_SOURCE_MANIFEST.csv"),
                "dependency_manifest_sha256": sha256(V4 / "V4_DEPENDENCY_MANIFEST.csv"),
                "dependency_references_sha256": sha256(V4 / "V4_DEPENDENCY_REFERENCES.csv")}
    write_json(V4 / "V4_PREFLIGHT_RECEIPT.json", receipt)
    return records, summary


def _load_scores(record: dict[str, Any]) -> tuple[pd.DataFrame, str]:
    path = Path(record["result_path"])
    score = record["score_column"]
    if path.suffix.lower() == ".parquet":
        available = set(pq.ParquetFile(path).schema_arrow.names)
        columns = [c for c in ["node_id", score, "degree", "undefined_reason"] if c in available]
        frame = pd.read_parquet(path, columns=columns)
    else:
        frame = pd.read_json(path, lines=True, compression="infer", dtype=False)
    if "node_id" not in frame or score not in frame:
        raise ValueError(f"expected node_id and {score} in {path}")
    if frame["node_id"].duplicated().any():
        raise ValueError(f"duplicate node IDs in {record['queue_id']}")
    frame["node_id"] = frame["node_id"].astype(str)
    frame[score] = pd.to_numeric(frame[score], errors="coerce")
    return frame, score


def _sha_id(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:20]


def _topology_pair_allowed(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return (a["canonical_layer"] == b["canonical_layer"]
            and a["canonical_layer"] in PROJECTION_LAYERS
            and a["window_id"] == b["window_id"]
            and a["cohort_fingerprint_sha256"] == b["cohort_fingerprint_sha256"]
            and a["network_fingerprint_sha256"] != b["network_fingerprint_sha256"]
            and a["weight_contract"] in ALLOWED_CROSS_WEIGHT
            and b["weight_contract"] in ALLOWED_CROSS_WEIGHT
            and a["weight_contract"] != b["weight_contract"])


def _pair_stratum(a: dict[str, Any], b: dict[str, Any]) -> str | None:
    same_hash = a["network_fingerprint_sha256"] == b["network_fingerprint_sha256"]
    if same_hash and a["weight_contract"] == b["weight_contract"]:
        return "SAME_GRAPH_SAME_WEIGHT"
    if _topology_pair_allowed(a, b):
        return "SAME_EDGE_SUPPORT_CROSS_WEIGHT"
    return None


def _casebook_sample_indices(ids: list[str], degree: np.ndarray, seed: str) -> tuple[np.ndarray, str]:
    n = len(ids)
    if n <= 5000:
        return np.arange(n, dtype=int), "FULL_EXACT"
    deg = np.asarray(degree, dtype=np.float64)
    if len(deg) != n:
        raise ValueError("casebook degree vector must align to node IDs")
    bins = np.full(n, -1, dtype=int)
    finite = np.isfinite(deg)
    if finite.any():
        finite_bins = pd.qcut(pd.Series(deg[finite]), q=5, labels=False, duplicates="drop").to_numpy(dtype=float)
        bins[np.flatnonzero(finite)] = np.nan_to_num(finite_bins, nan=0).astype(int)
    chosen: list[int] = []
    for bucket in sorted(set(bins.tolist())):
        candidates = np.flatnonzero(bins == bucket).tolist()
        candidates.sort(key=lambda i: hashlib.sha256(f"{seed}|{ids[i]}".encode("utf-8")).hexdigest())
        chosen.extend(candidates[:CASEBOOK_SAMPLE_PER_DEGREE_QUINTILE])
    return np.asarray(sorted(set(chosen)), dtype=int), "STRATIFIED_DEGREE_QUINTILES_PLUS_MISSING_FIXED_SHA256_SAMPLE"


def _make_casebook(
    ids: list[str], score_a: np.ndarray, score_b: np.ndarray, rank_a: np.ndarray, rank_b: np.ndarray,
    orientation_a: str, orientation_b: str, exposure: np.ndarray, degree: np.ndarray,
    record_a: dict[str, Any], record_b: dict[str, Any], comparison_id: str, sample_basis: str,
) -> list[dict[str, Any]]:
    target_ids = {"B27J", "G02C"} if record_a["canonical_layer"] == "CPC_subclass_projection" and record_a["window_id"] == "year_2017" else set()
    sample_idx, sample_mode = _casebook_sample_indices(ids, degree, "V4_CASEBOOK_SEED_20261214_1")
    if sample_mode != "FULL_EXACT":
        sampled = exact_pair_counts(rank_a[sample_idx], rank_b[sample_idx])
        sampled_exposure = np.asarray(sampled["reversal_exposure"], dtype=np.int64)
        exposure_map = {int(i): int(v) for i, v in zip(sample_idx, sampled_exposure)}
        source = "WITHIN_STRATIFIED_SAMPLE_ONLY"
    else:
        exposure_map = {i: int(v) for i, v in enumerate(exposure)}
        source = "FULL_POPULATION_EXACT"
    order = sorted(range(len(ids)), key=lambda i: (-exposure_map.get(i, 0), -abs(rank_a[i] - rank_b[i]), ids[i]))
    selected = [i for i in order if exposure_map.get(i, 0) > 0][:CASEBOOK_PER_PAIR]
    for i, node in enumerate(ids):
        if node in target_ids and i not in selected:
            selected.append(i)
    out: list[dict[str, Any]] = []
    for i in selected:
        out.append({
            "comparison_id": comparison_id, "queue_id_a": record_a["queue_id"], "queue_id_b": record_b["queue_id"],
            "method_a": record_a["method_id"], "method_b": record_b["method_id"],
            "network_layer": record_a["canonical_layer"], "window_id": record_a["window_id"],
            "network_fingerprint_a": record_a["network_fingerprint_sha256"], "network_fingerprint_b": record_b["network_fingerprint_sha256"],
            "node_id": ids[i], "score_a": score_a[i], "score_b": score_b[i],
            "rank_a_best1": rank_a[i], "rank_b_best1": rank_b[i],
            "percentile_rank_gap": abs(rank_a[i] - rank_b[i]) / len(ids),
            "reversal_partner_count": exposure_map.get(i, 0), "casebook_scope": source,
            "casebook_sampling_rule": sample_mode, "casebook_sample_n": len(sample_idx),
            "degree_at_node": float(degree[i]) if np.isfinite(degree[i]) else None,
            "degree_missing": not bool(np.isfinite(degree[i])),
            "named_target": "B27J_G02C_2017" if ids[i] in target_ids else "",
        })
    return out


def _graph_descriptors(group: pd.DataFrame, degree: np.ndarray, n_defined: int, record: dict[str, Any]) -> dict[str, Any]:
    values = np.asarray(degree, dtype=np.float64)
    values = values[np.isfinite(values)]
    n = int(record.get("graph_node_count") or 0) or len(group.index)
    edge_value = record.get("graph_edge_count")
    edges = int(edge_value) if edge_value not in (None, "") else None
    directed = "directed" in str(record.get("graph_type", "")).lower()
    density = (edges / (n * (n - 1))) if directed and edges is not None and n > 1 else (
        2.0 * edges / (n * (n - 1)) if edges is not None and n > 1 else None)
    isolates = record.get("graph_isolate_count")
    isolate_n = int(isolates) if isolates not in (None, "") else (int(np.sum(values == 0)) if len(values) else None)
    return {
        "node_universe_n": n, "mean_degree": float(values.mean()) if len(values) else None,
        "median_degree": float(np.median(values)) if len(values) else None,
        "degree_defined_n": int(len(values)),
        "isolate_n": isolate_n,
        "isolate_share": isolate_n / n if isolate_n is not None and n else None,
        "edge_count_from_network_manifest": edges,
        "global_graph_density_from_network_manifest": density,
        "local_density_mean": None,
        "local_density_status": "NOT_AVAILABLE_DENSITY_CONTROL_NOT_METHOD_VALIDATED_FOR_THIS_LANE",
        "graph_type": record.get("graph_type", ""),
        "defined_share": n_defined / n if n else None,
        "global_clustering": None, "community_modularity": None,
        "clustering_community_status": "NEEDS_RESEARCH_REVIEW; no validated clustering statistic or frozen community algorithm/partition contract in the bound inputs",
    }


def _analyse_unit(unit_key: tuple[str, str, str], unit_records: list[dict[str, Any]], relations: dict[tuple[str, str], str]) -> dict[str, Any]:
    started = time.monotonic()
    available = psutil.virtual_memory().available
    if available < MIN_AVAILABLE_RAM:
        raise MemoryError(f"available RAM {available} below 8 GiB gate")
    proc = psutil.Process()
    if proc.memory_info().rss > MAX_GROUP_RSS:
        raise MemoryError("runner RSS already above 4 GiB before unit")

    unit_records = sorted(unit_records, key=lambda r: (r["method_id"], r["network_fingerprint_sha256"], r["queue_id"]))
    series: dict[str, pd.Series] = {}
    presence_series: dict[str, pd.Series] = {}
    degree_series_by_cell: dict[str, pd.Series] = {}
    metadata = {r["queue_id"]: r for r in unit_records}
    for rec in unit_records:
        frame, score_column = _load_scores(rec)
        s = frame.set_index("node_id")[score_column]
        s.name = rec["queue_id"]
        series[rec["queue_id"]] = s
        presence = pd.Series(True, index=s.index, name=rec["queue_id"])
        presence_series[rec["queue_id"]] = presence
        if "degree" in frame.columns:
            degree_series_by_cell[rec["queue_id"]] = frame.set_index("node_id")["degree"].astype(float)
    matrix = pd.concat(series.values(), axis=1, join="outer") if series else pd.DataFrame()
    presence_matrix = pd.concat(presence_series.values(), axis=1, join="outer").fillna(False) if presence_series else pd.DataFrame()
    if matrix.empty:
        return {"status": "NO_NODE_SCORE_COLUMNS", "rows": {}}
    matrix.index = matrix.index.astype(str)
    matrix = matrix.sort_index(kind="mergesort")
    ids = matrix.index.tolist()
    agreement: list[dict[str, Any]] = []
    casebook: list[dict[str, Any]] = []
    degree_rows: list[dict[str, Any]] = []
    network_rows: list[dict[str, Any]] = []

    for rec in unit_records:
        col = rec["queue_id"]
        vals = matrix[col].to_numpy(dtype=np.float64)
        degree_series = degree_series_by_cell.get(col)
        if degree_series is None:
            degree = np.full(len(matrix), np.nan, dtype=np.float64)
        else:
            degree_series.index = degree_series.index.astype(str)
            degree = degree_series.reindex(matrix.index).to_numpy(dtype=np.float64)
        degree_valid = np.isfinite(degree)
        mask = np.isfinite(vals) & degree_valid
        if mask.sum() >= 2:
            method_ranks = best_ranks(vals[mask], rec["score_direction"])
            degree_ranks = best_ranks(degree[mask], "DIRECT")
            rho = float(np.corrcoef(method_ranks, degree_ranks)[0, 1]) if np.std(method_ranks) and np.std(degree_ranks) else float("nan")
        else:
            rho = float("nan")
        degree_rows.append({
            "queue_id": col, "method_id": rec["method_id"], "family_id": rec["family_id"],
            "method_category": rec["method_category"], "network_layer": rec["canonical_layer"],
            "window_id": rec["window_id"], "window_class": rec["window_class"],
            "network_fingerprint_sha256": rec["network_fingerprint_sha256"],
            "cohort_fingerprint_sha256": rec["cohort_fingerprint_sha256"],
            "weight_contract": rec["weight_contract"], "score_direction": rec["score_direction"],
            "score_column": rec["score_column"], "n_defined_score_degree": int(mask.sum()),
            "degree_aligned_spearman": rho,
        })

    for qid_a, qid_b in itertools.combinations(matrix.columns.tolist(), 2):
        ra = metadata[qid_a]
        rb = metadata[qid_b]
        stratum = _pair_stratum(ra, rb)
        if not stratum or ra["method_id"] == rb["method_id"]:
            continue
        va = matrix[qid_a].to_numpy(dtype=np.float64)
        vb = matrix[qid_b].to_numpy(dtype=np.float64)
        valid = np.isfinite(va) & np.isfinite(vb)
        if int(valid.sum()) < 2:
            continue
        pair_ids = [ids[i] for i in np.flatnonzero(valid)]
        score_a = va[valid]
        score_b = vb[valid]
        summary, ranks_a, ranks_b, exposure = compare_scores(pair_ids, score_a, score_b,
                                                               ra["score_direction"], rb["score_direction"], TOP_FRACTION)
        comparison_id = _sha_id(unit_key[0], unit_key[1], unit_key[2], ra["network_fingerprint_sha256"],
                                rb["network_fingerprint_sha256"], ra["method_id"], rb["method_id"], stratum)
        relation = relations.get(tuple(sorted((ra["method_id"], rb["method_id"]))), "")
        high = (summary["n_common_defined"] >= 30 and summary["spearman_rho"] >= NEAR_RHO
                and summary["kendall_tau_b"] >= NEAR_TAU and summary["top_jaccard"] >= NEAR_TOP_JACCARD)
        domain_a = presence_matrix[qid_a].to_numpy(dtype=bool)
        domain_b = presence_matrix[qid_b].to_numpy(dtype=bool)
        shared_domain = domain_a & domain_b
        node_sets_a = int(domain_a.sum())
        node_sets_b = int(domain_b.sum())
        n_shared_domain = int(shared_domain.sum())
        score_a_full = matrix[qid_a].to_numpy(dtype=np.float64)
        score_b_full = matrix[qid_b].to_numpy(dtype=np.float64)
        null_a_shared = int(np.sum(shared_domain & ~np.isfinite(score_a_full)))
        null_b_shared = int(np.sum(shared_domain & ~np.isfinite(score_b_full)))
        row = {
            "comparison_id": comparison_id, "grain": "node", "network_layer": unit_key[0],
            "window_id": unit_key[1], "window_class": ra["window_class"],
            "cohort_fingerprint_sha256": unit_key[2], "weight_stratum": stratum,
            "network_fingerprint_a": ra["network_fingerprint_sha256"], "network_fingerprint_b": rb["network_fingerprint_sha256"],
            "weight_a": ra["weight_contract"], "weight_b": rb["weight_contract"],
            "queue_id_a": qid_a, "queue_id_b": qid_b, "method_a": ra["method_id"], "method_b": rb["method_id"],
            "family_a": ra["family_id"], "family_b": rb["family_id"],
            "family_relation": ("UNRESOLVED" if not ra["family_id"] or not rb["family_id"] else
                                "SAME_FAMILY" if ra["family_id"] == rb["family_id"] else "CROSS_FAMILY"),
            "category_a": ra["method_category"], "category_b": rb["method_category"],
            "score_column_a": ra["score_column"], "score_column_b": rb["score_column"],
            "orientation_a": ra["score_direction"], "orientation_b": rb["score_direction"],
            "n_nodes_a": node_sets_a, "n_nodes_b": node_sets_b,
            "n_node_ids_shared": n_shared_domain,
            "n_common_defined": summary["n_common_defined"],
            "n_null_a_on_shared": null_a_shared, "n_null_b_on_shared": null_b_shared,
            "n_null_either_on_shared": int(np.sum(shared_domain & (~np.isfinite(score_a_full) | ~np.isfinite(score_b_full)))),
            "spearman_rho_best1": summary["spearman_rho"], "kendall_tau_b_best1": summary["kendall_tau_b"],
            "concordant_pairs": summary["concordant_pairs"], "discordant_pairs": summary["discordant_pairs"],
            "comparable_pairs": summary["comparable_pairs"], "reversal_frequency": summary["reversal_frequency"],
            "reversal_rate_all_pairs": summary["reversal_rate_all_pairs"],
            "mean_abs_percentile_rank_gap": summary["mean_abs_percentile_rank_gap"],
            "median_abs_percentile_rank_gap": summary["median_abs_percentile_rank_gap"],
            "top_decile_n_a": summary["top_a_n"], "top_decile_pct_a": summary["top_a_pct"],
            "top_decile_n_b": summary["top_b_n"], "top_decile_pct_b": summary["top_b_pct"],
            "top_decile_jaccard": summary["top_jaccard"],
            "empirical_near_rank_agreement": "HIGH_EMPIRICAL_ONLY" if high else "NO",
            "mathematical_equivalence": "DOCUMENTED_DEFINITIONAL_RELATION" if relation else "NOT_ESTABLISHED",
            "definitional_relation_source": relation,
            "multiple_comparison_note": "descriptive; no familywise significance claim",
        }
        agreement.append(row)
        # Exact full-population exposure for <=5000 nodes; fixed stratified
        # sample for larger units. The global reversal frequency remains exact.
        degree_a = degree_series_by_cell.get(qid_a)
        if degree_a is None:
            valid_degree = np.full(len(pair_ids), np.nan, dtype=np.float64)
        else:
            degree_a.index = degree_a.index.astype(str)
            valid_degree = degree_a.reindex(np.asarray(pair_ids, dtype=str)).to_numpy(dtype=np.float64)
        casebook.extend(_make_casebook(pair_ids, score_a, score_b, ranks_a, ranks_b, ra["score_direction"],
                                       rb["score_direction"], exposure, valid_degree, ra, rb,
                                       comparison_id, ""))
        degree_a = degree_series_by_cell.get(qid_a)
        if degree_a is None:
            degree_a_full = np.full(len(matrix), np.nan, dtype=np.float64)
        else:
            degree_a.index = degree_a.index.astype(str)
            degree_a_full = degree_a.reindex(matrix.index).to_numpy(dtype=np.float64)
        network_desc = _graph_descriptors(matrix, degree_a_full, int(valid.sum()), ra)
        network_rows.append({
            "comparison_id": comparison_id, "network_layer": unit_key[0], "window_id": unit_key[1],
            "window_class": ra["window_class"], "weight_stratum": stratum,
            "network_fingerprint_a": ra["network_fingerprint_sha256"], "network_fingerprint_b": rb["network_fingerprint_sha256"],
            "method_a": ra["method_id"], "method_b": rb["method_id"],
            "degree_aligned_spearman_a": next((x["degree_aligned_spearman"] for x in degree_rows if x["queue_id"] == qid_a), None),
            "degree_aligned_spearman_b": next((x["degree_aligned_spearman"] for x in degree_rows if x["queue_id"] == qid_b), None),
            "family_relation": ("UNRESOLVED" if not ra["family_id"] or not rb["family_id"] else
                                "SAME_FAMILY" if ra["family_id"] == rb["family_id"] else "CROSS_FAMILY"),
            "spearman_rho_best1": summary["spearman_rho"], "kendall_tau_b_best1": summary["kendall_tau_b"],
            "reversal_frequency": summary["reversal_frequency"], "mean_abs_percentile_rank_gap": summary["mean_abs_percentile_rank_gap"],
            **network_desc,
        })

    if time.monotonic() - started > MAX_UNIT_WALL_SECONDS:
        raise TimeoutError(f"analysis unit exceeded {MAX_UNIT_WALL_SECONDS}s")
    if proc.memory_info().rss > MAX_GROUP_RSS:
        raise MemoryError(f"unit peak RSS exceeded 4 GiB: {proc.memory_info().rss}")
    return {"status": "PASS", "rows": {"agreement": agreement, "casebook": casebook,
            "degree": degree_rows, "network": network_rows},
            "runtime_seconds": time.monotonic() - started,
            "peak_rss_bytes": proc.memory_info().rss}


def _unit_id(key: tuple[str, str, str]) -> str:
    return _sha_id(*key)


def _read_worker_message(receiver: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Return either a worker payload or a structured EOF/pipe diagnostic."""
    try:
        if receiver.poll():
            return receiver.recv(), None
        return None, None
    except (EOFError, OSError) as exc:
        return None, {"exception": type(exc).__name__, "message": str(exc),
                      "winerror": getattr(exc, "winerror", None),
                      "errno": getattr(exc, "errno", None)}


def _unit_checkpoint_valid(unit_dir: Path, expected_unit_hash: str) -> bool:
    p = unit_dir / "CHECKPOINT.json"
    if not p.exists():
        return False
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("unit_input_sha256") != expected_unit_hash or d.get("status") != "PASS":
            return False
        return all(sha256(unit_dir / name) == expected for name, expected in d.get("outputs", {}).items())
    except (OSError, json.JSONDecodeError, FileNotFoundError):
        return False


def _write_unstarted_blocked_checkpoint(unit_dir: Path, payload: dict[str, Any]) -> bool:
    """Write a stop marker without replacing verified work or terminal failures."""
    checkpoint = unit_dir / "CHECKPOINT.json"
    if checkpoint.exists():
        try:
            previous = json.loads(checkpoint.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"cannot update corrupt unit checkpoint {checkpoint}") from exc
        if previous.get("unit_input_sha256") != payload.get("unit_input_sha256"):
            raise RuntimeError(f"unit input fingerprint changed for {unit_dir.name}")
        if previous.get("status") in {"PASS", "BLOCKED", "BLOCKED_RESOURCE"}:
            return False
    write_json(checkpoint, payload)
    return True


def _unit_worker(connection: Any, unit_key: tuple[str, str, str], unit_records: list[dict[str, Any]],
                 relations: dict[tuple[str, str], str], staging_dir: str) -> None:
    """Spawn-safe isolated unit worker; it writes only to its V4 staging directory."""
    try:
        result = _analyse_unit(unit_key, unit_records, relations)
        if result.get("status") != "PASS":
            raise RuntimeError(result.get("status", "UNIT_NOT_PASS"))
        stage = Path(staging_dir)
        hashes = {}
        for kind, filename in OUTPUT_KINDS.items():
            output = stage / filename
            write_csv(output, result["rows"][kind], OUTPUT_SCHEMA_COLUMNS[filename])
            hashes[filename] = sha256(output)
        connection.send({"status": "PASS", "runtime_seconds": result["runtime_seconds"],
                         "peak_rss_bytes_worker_reported": result["peak_rss_bytes"],
                         "outputs": hashes})
    except BaseException as exc:
        try:
            connection.send({"status": "BLOCKED", "reason": f"{type(exc).__name__}:{exc}",
                             "worker_traceback": traceback.format_exc()})
        except (BrokenPipeError, EOFError, OSError):
            pass
    finally:
        connection.close()


def _execute_unit_bounded(unit_key: tuple[str, str, str], unit_records: list[dict[str, Any]],
                          relations: dict[tuple[str, str], str], unit_dir: Path,
                          attempt_count: int) -> dict[str, Any]:
    """Run a single unit in a killable process with hard RAM and wall-time limits."""
    stage = unit_dir / f"attempt_{attempt_count:02d}.staging"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    for record in unit_records:
        _verify_record_bound_files(record)
    context = mp.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(
        target=_unit_worker,
        args=(sender, unit_key, unit_records, relations, str(stage)),
        name=f"shb-v4-unit-{_unit_id(unit_key)}",
    )
    child.start()
    sender.close()
    started = time.monotonic()
    peak_rss = 0
    payload: dict[str, Any] | None = None
    block_reason = ""
    ipc_error: dict[str, Any] | None = None
    parent = psutil.Process()

    def receive_if_ready() -> None:
        nonlocal payload, ipc_error
        if payload is not None or ipc_error is not None:
            return
        payload, ipc_error = _read_worker_message(receiver)

    try:
        while child.is_alive():
            elapsed = time.monotonic() - started
            try:
                child_rss = psutil.Process(child.pid).memory_info().rss
                parent_rss = parent.memory_info().rss
                peak_rss = max(peak_rss, child_rss + parent_rss)
            except psutil.Error:
                child_rss = 0
            if peak_rss > MAX_GROUP_RSS:
                block_reason = f"RESOURCE_BLOCKED_RSS_LIMIT:{peak_rss}"
                child.terminate()
                break
            if elapsed > MAX_UNIT_WALL_SECONDS:
                block_reason = f"RESOURCE_BLOCKED_WALL_LIMIT:{int(elapsed)}"
                child.terminate()
                break
            receive_if_ready()
            child.join(timeout=0.25)
        child.join(timeout=5)
        if child.is_alive():
            child.kill()
            child.join(timeout=5)
            block_reason = block_reason or "RESOURCE_BLOCKED_CHILD_DID_NOT_EXIT"
        receive_if_ready()
        if block_reason:
            return {"status": "BLOCKED_RESOURCE", "reason": block_reason,
                    "runtime_seconds": time.monotonic() - started, "peak_rss_bytes": peak_rss,
                    "child_pid": child.pid, "child_exitcode": child.exitcode, "ipc_error": ipc_error}
        if child.exitcode != 0 or not payload or payload.get("status") != "PASS":
            if payload:
                reason = payload.get("reason", "CHILD_RETURNED_NON_PASS")
            elif ipc_error:
                reason = (f"IPC_CHANNEL_CLOSED_WITHOUT_RESULT:{ipc_error['exception']}"
                          f";winerror={ipc_error.get('winerror')};child_exitcode={child.exitcode}")
            else:
                reason = f"CHILD_EXIT_WITHOUT_RECEIPT:child_exitcode={child.exitcode}"
            return {"status": "BLOCKED", "reason": reason,
                    "runtime_seconds": time.monotonic() - started, "peak_rss_bytes": peak_rss,
                    "child_pid": child.pid, "child_exitcode": child.exitcode, "ipc_error": ipc_error,
                    "worker_traceback": payload.get("worker_traceback") if payload else None}
        for filename, expected_hash in payload["outputs"].items():
            if sha256(stage / filename) != expected_hash:
                return {"status": "BLOCKED", "reason": f"STAGING_OUTPUT_HASH_MISMATCH:{filename}",
                        "runtime_seconds": time.monotonic() - started, "peak_rss_bytes": peak_rss}
        for filename in OUTPUT_KINDS.values():
            _replace_with_bounded_retry(stage / filename, unit_dir / filename)
        return {"status": "PASS", "runtime_seconds": payload["runtime_seconds"],
                "peak_rss_bytes": max(peak_rss, int(payload.get("peak_rss_bytes_worker_reported", 0))),
                "outputs": payload["outputs"], "child_pid": child.pid,
                "child_exitcode": child.exitcode, "ipc_error": None}
    finally:
        receiver.close()
        if child.is_alive():
            child.terminate()
            child.join(timeout=5)
        if stage.exists():
            shutil.rmtree(stage)


def _wait_start_gate(timeout_seconds: int = 4 * 60 * 60) -> tuple[bool, dict[str, Any]]:
    deadline = time.monotonic() + timeout_seconds
    state_path = ROOT / "state" / "heartbeat.json"
    last_state: dict[str, Any] = {}
    while True:
        available = psutil.virtual_memory().available
        try:
            last_state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            last_state = {"status": "UNREADABLE", "current_jobs": []}
        db_path = ROOT / "state" / "queue.sqlite"
        try:
            with sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=1) as connection:
                queue_counts = {str(status): int(count) for status, count in connection.execute(
                    "SELECT state, COUNT(*) FROM jobs GROUP BY state"
                )}
            runnable = sum(queue_counts.get(status, 0) for status in ("PENDING", "RETRY", "RUNNING"))
        except (OSError, sqlite3.Error):
            queue_counts = {"READ_ERROR": -1}
            runnable = 1
        busy = (last_state.get("status") != "IDLE" or bool(last_state.get("current_jobs"))
                or runnable > 0)
        last_state["available_ram_bytes_at_gate"] = available
        last_state["supervisor_gate_busy"] = busy
        last_state["supervisor_queue_status_counts"] = queue_counts
        if available >= MIN_AVAILABLE_RAM and not busy:
            return True, last_state
        if time.monotonic() >= deadline:
            last_state["gate_timeout_seconds"] = timeout_seconds
            return False, last_state
        write_json(V4 / "RUNNER_WAIT_STATE.json", {"status": "PAUSED_BEFORE_NEW_UNIT", "updated_utc": utc_now(), **last_state})
        time.sleep(60)


def _aggregate_units(units_root: Path, filename: str, output: Path) -> int:
    sources = []
    for unit_dir in sorted(units_root.glob("unit_*")):
        result_path = unit_dir / filename
        checkpoint_path = unit_dir / "CHECKPOINT.json"
        if not checkpoint_path.is_file():
            continue
        checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
        if checkpoint.get("status") != "PASS":
            continue
        if not _unit_checkpoint_valid(unit_dir, checkpoint.get("unit_input_sha256", "")):
            raise RuntimeError(f"aggregate found invalid PASS checkpoint: {unit_dir.name}")
        if result_path.is_file():
            sources.append(result_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = output.with_suffix(output.suffix + ".tmp")
    columns = OUTPUT_SCHEMA_COLUMNS.get(filename)
    if columns is None:
        raise RuntimeError(f"no canonical output schema registered for {filename}")
    total = 0
    with temp.open("w", encoding="utf-8-sig", newline="") as out_stream:
        writer = csv.DictWriter(out_stream, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for source in sources:
            with source.open("r", encoding="utf-8-sig", newline="") as in_stream:
                reader = csv.DictReader(in_stream)
                current = reader.fieldnames or []
                if columns != current:
                    raise RuntimeError(f"unit output schema mismatch in {source}")
                for row in reader:
                    writer.writerow(row)
                    total += 1
    os.replace(temp, output)
    return total


def _build_selection_bias_rows(
    account_rows: list[dict[str, str]], ledger_rows: list[dict[str, str]], mapping_rows: list[dict[str, str]],
) -> list[dict[str, Any]]:
    ledger = {r.get("method_id", ""): r for r in ledger_rows}
    mapping = {r.get("method_id", ""): r for r in mapping_rows}
    dimensions: dict[str, dict[str, Counter[str]]] = defaultdict(lambda: defaultdict(Counter))
    reasons: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    status_fields = (
        "ACCEPTED_PRODUCTION_RESULT", "BLOCKED", "REUSE_ACCEPTED", "NOT_APPLICABLE",
        "NOT_APPLICABLE_DOMAIN", "ACCEPTED_VIA_EXTENSION", "EQUIVALENCE_SIDECAR",
    )
    for row in account_rows:
        method = row.get("method_id", "") or "UNMAPPED"
        method_meta = ledger.get(method, {})
        map_meta = mapping.get(method, {})
        family = method_meta.get("family_name") or method_meta.get("family_id") or "UNMAPPED"
        category = method_meta.get("category") or "UNMAPPED"
        layer = row.get("network_layer", "") or "UNMAPPED"
        window = row.get("window", "") or "UNMAPPED"
        weight = map_meta.get("weight_use") or "UNMAPPED"
        strata = {
            "OVERALL": "ALL", "METHOD_ID": method, "METHOD_CATEGORY": category,
            "METHOD_FAMILY": family, "NETWORK_LAYER": layer, "WINDOW_ID": window,
            "WINDOW_CLASS": window_class(window), "WEIGHT_CONTRACT": weight,
            "METHOD_X_NETWORK_LAYER": f"{method}|{layer}",
        }
        status = row.get("effective_status", "")
        if status not in status_fields:
            raise RuntimeError(f"unknown effective status in frozen cell account: {row.get('queue_id')}:{status}")
        for dimension, level in strata.items():
            dimensions[dimension][level][status] += 1
            if status == "BLOCKED":
                reasons[(dimension, level)][row.get("reason_family", "") or "UNSPECIFIED"] += 1

    total_accepted = sum(c["ACCEPTED_PRODUCTION_RESULT"] for c in dimensions["OVERALL"].values())
    total_risk = sum(c["ACCEPTED_PRODUCTION_RESULT"] + c["BLOCKED"] for c in dimensions["OVERALL"].values())
    rows: list[dict[str, Any]] = []
    for dimension in sorted(dimensions):
        for level, counts in sorted(dimensions[dimension].items()):
            accepted = counts["ACCEPTED_PRODUCTION_RESULT"]
            blocked = counts["BLOCKED"]
            risk = accepted + blocked
            accepted_share = accepted / total_accepted if total_accepted else None
            risk_share = risk / total_risk if total_risk else None
            rows.append({
                "dimension": dimension, "level": level,
                "accepted_cells": accepted, "effective_blocked_cells": blocked,
                "selection_denominator_accepted_plus_blocked": risk,
                "accepted_inclusion_rate": accepted / risk if risk else None,
                "accepted_share_of_accepted": accepted_share,
                "share_of_accepted_plus_blocked": risk_share,
                "accepted_share_enrichment_ratio": accepted_share / risk_share if accepted_share is not None and risk_share else None,
                "reuse_cells_excluded_from_rate": counts["REUSE_ACCEPTED"],
                "raw_not_applicable_cells": counts["NOT_APPLICABLE"],
                "domain_not_applicable_cells": counts["NOT_APPLICABLE_DOMAIN"],
                "extension_covered_cells_not_counted_as_new_accepted": counts["ACCEPTED_VIA_EXTENSION"],
                "equivalence_sidecar_cells_not_counted_as_new_accepted": counts["EQUIVALENCE_SIDECAR"],
                "blocked_reason_family_counts": dict(sorted(reasons[(dimension, level)].items())),
                "outcome_missingness_status": "BLOCKED_CELLS_HAVE_NO_ACCEPTED_NODE_OUTCOME; NO_MAR_ASSUMPTION",
            })
    return rows


def _write_blocked_selection(records: list[dict[str, Any]]) -> dict[str, Any]:
    account = read_csv(EFFECTIVE_STATUS_ACCOUNT)
    ledger_rows = read_csv(METHOD_LEDGER)
    mapping_rows = read_csv(METHOD_MAPPING)
    selection_rows = _build_selection_bias_rows(account, ledger_rows, mapping_rows)
    all_row = next(r for r in selection_rows if r["dimension"] == "OVERALL" and r["level"] == "ALL")
    expected = {"accepted_cells": 2632, "effective_blocked_cells": 7781,
                "reuse_cells_excluded_from_rate": 275, "raw_not_applicable_cells": 1975,
                "domain_not_applicable_cells": 850, "extension_covered_cells_not_counted_as_new_accepted": 271,
                "equivalence_sidecar_cells_not_counted_as_new_accepted": 25}
    if any(all_row.get(key) != value for key, value in expected.items()):
        raise RuntimeError("frozen effective-status account failed selection-bias denominator reconciliation")
    write_csv(V4 / "V4_SELECTION_BIAS.csv", selection_rows)
    by_reason = Counter()
    for row in account:
        if row.get("effective_status") == "BLOCKED":
            by_reason[row.get("reason_family", "") or "UNSPECIFIED"] += 1
    method_rows = [r for r in selection_rows if r["dimension"] == "METHOD_ID" and r["selection_denominator_accepted_plus_blocked"] >= 10]
    ordered = sorted(method_rows, key=lambda r: (r["accepted_inclusion_rate"], r["method_id"] if "method_id" in r else r["level"]))
    lowest = ordered[:10]
    highest = sorted(method_rows, key=lambda r: (-r["accepted_inclusion_rate"], r["level"]))[:10]
    summary = {
        "schema": "shb-v4-selection-bias-summary/1",
        "status": "VERIFIED_CELL_SELECTION_DISTRIBUTION__OUTCOME_BIAS_INCONCLUSIVE",
        "queue_sha256": EXPECTED_QUEUE_SHA, "effective_account_sha256": sha256(EFFECTIVE_STATUS_ACCOUNT),
        "counts": expected, "selection_denominator": all_row["selection_denominator_accepted_plus_blocked"],
        "overall_inclusion_rate": all_row["accepted_inclusion_rate"],
        "dimension_counts": dict(sorted(Counter(r["dimension"] for r in selection_rows).items())),
        "blocked_reason_family_counts": dict(sorted(by_reason.items())),
        "method_strata_n_at_least_10": len(method_rows),
        "lowest_method_inclusion_rates": [{"method_id": r["level"], "accepted": r["accepted_cells"],
                                            "blocked": r["effective_blocked_cells"],
                                            "rate": r["accepted_inclusion_rate"]} for r in lowest],
        "highest_method_inclusion_rates": [{"method_id": r["level"], "accepted": r["accepted_cells"],
                                             "blocked": r["effective_blocked_cells"],
                                             "rate": r["accepted_inclusion_rate"]} for r in highest],
        "selection_model": "descriptive accepted-vs-effective-blocked cell composition; reuse/N-A/extension/equivalence shown separately",
        "correction": "none; no validated inclusion-probability model",
        "inferential_limit": "Outcome-level selection bias cannot be identified because blocked cells have no accepted node scores; status/reason composition does not establish missing-at-random or outcome bias direction.",
    }
    write_json(V4 / "V4_SELECTION_BIAS_SUMMARY.json", summary)
    lines = [
        "# V4 Selection and Missingness Assessment", "",
        f"Frozen Queue SHA-256: `{EXPECTED_QUEUE_SHA}`. The audited effective status account has {len(account):,} cells.",
        "",
        "## Cell selection denominator",
        "",
        f"The descriptive inclusion denominator is Accepted + effective Blocked = {all_row['selection_denominator_accepted_plus_blocked']:,}; Accepted={all_row['accepted_cells']:,}, effective Blocked={all_row['effective_blocked_cells']:,}, inclusion rate={all_row['accepted_inclusion_rate']:.4f}.",
        f"Reuse ({all_row['reuse_cells_excluded_from_rate']:,}), raw N/A ({all_row['raw_not_applicable_cells']:,}), domain N/A ({all_row['domain_not_applicable_cells']:,}), extension coverage ({all_row['extension_covered_cells_not_counted_as_new_accepted']:,}), and equivalence sidecars ({all_row['equivalence_sidecar_cells_not_counted_as_new_accepted']:,}) are reported separately, not treated as new Accepted outcomes.",
        "",
        "Inclusion rates and accepted-share enrichment are tabulated by method, method family/category, network layer, weight contract, and time window in `V4_SELECTION_BIAS.csv`. These are queue-cell composition measures, not estimates of node-score bias. The 7,781 blocked cells have no accepted node outcomes; outcome-level bias direction and missing-at-random status are not identifiable from this dataset.",
        "",
        "No inverse-probability correction was applied: the blocking process is heterogeneous and no validated cell-level inclusion-probability model exists. Blocker reason families describe pipeline gates; they are not empirical evidence that the corresponding structural-hole values are high, low, or systematically biased.",
        "",
        "## Effective blocked reason-family counts (pipeline context only)", "",
        "| Reason family | Cells |", "|---|---:|",
    ]
    lines.extend(f"| {reason} | {count:,} |" for reason, count in sorted(by_reason.items(), key=lambda x: (-x[1], x[0])))
    lines += ["", "Verdict: cell selection distribution is `VERIFIED`; outcome-level selection bias is `INCONCLUSIVE`.", ""]
    (V4 / "V4_BLOCKED_SELECTION_BIAS.md").write_text("\n".join(lines), encoding="utf-8")
    return summary


def _write_method_review(records: list[dict[str, Any]]) -> None:
    by_method: dict[str, dict[str, Any]] = {}
    for row in records:
        if row.get("status") == "ACCEPTED_PRODUCTION_RESULT":
            by_method.setdefault(row["method_id"], row)
    ledger = {r["method_id"]: r for r in read_csv(METHOD_LEDGER)}
    rows = []
    for method, rec in sorted(by_method.items()):
        status = rec.get("analysis_eligibility", "")
        if status == "PASS":
            review = "DIRECTION_AND_OUTPUT_MAPPED; empirical comparison permitted only within compatible graph/window/cohort groups"
        elif status == "EXCLUDED_NON_NODE_GRAIN":
            review = "NOT_APPLICABLE_TO_NODE_RANKING; preserve dyadic/edge output as separate native unit"
        else:
            review = "NEEDS_RESEARCH_REVIEW; output/direction/construct not covered by frozen R12 mapping; excluded from directional ranking"
        l = ledger.get(method, {})
        rows.append({"method_id": method, "family_id": l.get("family_id", ""), "family_name": l.get("family_name", ""),
                     "category": l.get("category", ""), "formula_status": l.get("formula_status", ""),
                     "doi": l.get("doi", ""), "formula_locators": l.get("formula_locators", ""),
                     "native_input_contract": l.get("native_input_contract", ""),
                     "native_output_contract": l.get("native_output_contract", ""),
                     "accepted_cells": l.get("accepted_cells", ""), "score_column": rec.get("score_column", ""),
                     "direction": rec.get("score_direction", ""), "direction_source": rec.get("direction_evidence", ""),
                     "direction_evidence_status": rec.get("direction_evidence_status", ""),
                     "analysis_eligibility": status, "V4_construct_review": review})
    write_csv(V4 / "V4_METHOD_BINDING_AUDIT.csv", rows)
    unresolved = [r for r in rows if r["analysis_eligibility"] != "PASS"]
    text = [
        "# Method construct and score-direction review",
        "",
        f"The latest Accepted Production Queue contains {len(by_method)} distinct method IDs. The 2016-12-13 method ledger has 56 IDs including six SHCE parameter variants; the V4 accepted set and the ledger are reconciled by ID in `V4_METHOD_BINDING_AUDIT.csv`.",
        "",
        "V4 uses the frozen R12 output-column/direction map, plus one explicit `constraint_directed_symmetrized` contract binding to raw Burt constraint. A method is not direction-aligned from its name alone. Empirical rank association is never treated as mathematical equivalence. Definitional equivalence is marked only when it is explicitly documented in the prior comparison source.",
        "",
        f"{len(unresolved)} method IDs are excluded from directional node ranking because their native output is dyadic/edge-level or the frozen direction/column mapping is unresolved. These are listed individually in the binding audit and remain `NEEDS_RESEARCH_REVIEW`; V4 does not infer a preferred direction.",
        "",
        "Methods with unresolved construct interpretation are not declared invalid. They remain outside the directional agreement estimand until their output and ranking direction are supported by a source-level method decision.",
        "",
        "Source records: `METHOD_AUDIT_LEDGER_20261213.csv`, the 88-method registry, and `METHOD_OUTPUT_COLUMN_MAPPING_V2.csv`; V4 carries their exact hashes in the contract and source manifest.",
        "",
    ]
    (V4 / "V4_METHOD_CONSTRUCT_REVIEW.md").write_text("\n".join(text), encoding="utf-8")


def _write_temporal(agreement_path: Path) -> int:
    rows = read_csv(agreement_path)
    groups: dict[tuple[str, str, str, str, str, str], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        window_class = r.get("window_class", "OTHER")
        if window_class not in {"ANNUAL", "ROLLING3", "ROLLING5", "POOLED"}:
            continue
        if window_class == "ANNUAL" and not re.search(r"20\d\d", r.get("window_id", "")):
            continue
        key = (r["network_layer"], r["method_a"], r["method_b"], r["weight_stratum"],
               r["family_a"] + "/" + r["family_b"], window_class)
        groups[key].append(r)
    temporal = []
    for key, series in groups.items():
        series.sort(key=lambda r: r["window_id"])
        rhos = _finite_numeric_values(series, "spearman_rho_best1")
        taus = _finite_numeric_values(series, "kendall_tau_b_best1")
        reversals = _finite_numeric_values(series, "reversal_frequency")
        adjacent = []
        if key[5] == "ANNUAL":
            for left, right in zip(series, series[1:]):
                yl = re.search(r"20\d\d", left["window_id"])
                yr = re.search(r"20\d\d", right["window_id"])
                if yl and yr and int(yr.group()) == int(yl.group()) + 1:
                    adjacent.append((left, right))
        temporal.append({
            "network_layer": key[0], "method_a": key[1], "method_b": key[2], "weight_stratum": key[3],
            "family_pair": key[4], "window_class": key[5],
            "window_role": "PRIMARY" if key[5] == "ANNUAL" else "SENSITIVITY",
            "windows_present": len(series), "window_ids": "|".join(r["window_id"] for r in series),
            "spearman_median": float(np.median(rhos)) if rhos else None,
            "spearman_min": min(rhos) if rhos else None, "spearman_max": max(rhos) if rhos else None,
            "tau_b_median": float(np.median(taus)) if taus else None,
            "reversal_frequency_median": float(np.median(reversals)) if reversals else None,
            "adjacent_year_comparisons": len(adjacent),
            "interpretation": "descriptive repeated windows; rolling and pooled windows overlap and are not independent",
        })
    write_csv(V4 / "V4_TEMPORAL_ROBUSTNESS.csv", temporal)
    return len(temporal)


def _finite_numeric_values(rows: list[dict[str, Any]], field: str) -> list[float]:
    values = []
    for row in rows:
        raw = row.get(field)
        if raw in (None, ""):
            continue
        value = float(raw)
        if math.isfinite(value):
            values.append(value)
    return values


def _write_family_similarity(agreement_path: Path) -> int:
    rows = read_csv(agreement_path)
    groups: dict[tuple[str, str, str, str], list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        family_a = row.get("family_a", "") or f"UNRESOLVED::{row.get('method_a', '')}"
        family_b = row.get("family_b", "") or f"UNRESOLVED::{row.get('method_b', '')}"
        family_a, family_b = sorted((family_a, family_b))
        key = (family_a, family_b, row.get("window_class", "OTHER"), row.get("weight_stratum", ""))
        groups[key].append(row)
    output = []
    for key, group in sorted(groups.items()):
        def numbers(field: str) -> list[float]:
            return [float(r[field]) for r in group if r.get(field) not in (None, "") and math.isfinite(float(r[field]))]
        rho = numbers("spearman_rho_best1")
        tau = numbers("kendall_tau_b_best1")
        reversal = numbers("reversal_frequency")
        jaccard = numbers("top_decile_jaccard")
        output.append({
            "family_a": key[0], "family_b": key[1],
            "family_relation": ("UNRESOLVED" if key[0].startswith("UNRESOLVED::") or key[1].startswith("UNRESOLVED::") else
                                "SAME_FAMILY" if key[0] == key[1] else "CROSS_FAMILY"),
            "window_class": key[2], "window_role": "PRIMARY" if key[2] == "ANNUAL" else "SENSITIVITY",
            "weight_stratum": key[3], "method_pair_comparisons": len(group),
            "distinct_method_pairs": len({tuple(sorted((r.get("method_a", ""), r.get("method_b", "")))) for r in group}),
            "spearman_median": float(np.median(rho)) if rho else None,
            "spearman_min": min(rho) if rho else None, "spearman_max": max(rho) if rho else None,
            "kendall_tau_b_median": float(np.median(tau)) if tau else None,
            "reversal_frequency_median": float(np.median(reversal)) if reversal else None,
            "top_decile_jaccard_median": float(np.median(jaccard)) if jaccard else None,
            "interpretation": "descriptive family aggregation; not mathematical equivalence or independent observations",
        })
    write_csv(V4 / "V4_FAMILY_SIMILARITY.csv", output)
    return len(output)


def _write_network_variant_scope(records: list[dict[str, Any]]) -> int:
    groups: dict[tuple[str, str, str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in records:
        if row.get("status") != "ACCEPTED_PRODUCTION_RESULT" or row.get("analysis_eligibility") != "PASS":
            continue
        key = (row.get("canonical_layer", ""), row.get("window_id", ""),
               row.get("cohort_fingerprint_sha256", ""), row.get("network_fingerprint_sha256", ""),
               row.get("weight_contract", ""), row.get("graph_type", ""))
        groups[key].append(row)
    output = []
    for key, group in sorted(groups.items()):
        representative = group[0]
        output.append({
            "network_layer": key[0], "window_id": key[1], "window_class": window_class(key[1]),
            "cohort_fingerprint_sha256": key[2], "network_fingerprint_sha256": key[3],
            "weight_contract": key[4], "graph_type": key[5],
            "node_count": representative.get("graph_node_count", ""),
            "edge_count": representative.get("graph_edge_count", ""),
            "isolate_count": representative.get("graph_isolate_count", ""),
            "max_degree": representative.get("graph_max_degree", ""),
            "accepted_cells": len(group), "method_ids": "|".join(sorted({r.get("method_id", "") for r in group})),
            "comparison_scope": "SAME_GRAPH_AND_WEIGHT; CROSS_WEIGHT_ONLY_WITHIN_FROZEN_PROJECTION_CONTRACT",
            "different_representations": "KEPT_SEPARATE; NO_DIRECT_SCORE_COMPARISON_ACROSS_LAYER_OR_NODE_DOMAIN",
        })
    write_csv(V4 / "V4_NETWORK_VARIANT_SCOPE.csv", output, [
        "network_layer", "window_id", "window_class", "cohort_fingerprint_sha256",
        "network_fingerprint_sha256", "weight_contract", "graph_type", "node_count", "edge_count",
        "isolate_count", "max_degree", "accepted_cells", "method_ids", "comparison_scope",
        "different_representations",
    ])
    return len(output)


def _count_csv_rows(path: Path) -> tuple[list[str], int]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        count = sum(1 for _ in reader)
    return header, count


def _automated_audit(records: list[dict[str, Any]], run_summary: dict[str, Any]) -> dict[str, Any]:
    preflight = json.loads((V4 / "V4_PREFLIGHT_RECEIPT.json").read_text(encoding="utf-8"))
    tests_path = V4 / "V4_TEST_RECEIPT.json"
    tests = json.loads(tests_path.read_text(encoding="utf-8")) if tests_path.exists() else {"status": "MISSING"}
    contract = json.loads((V4 / "config" / "V4_ANALYSIS_CONTRACT.json").read_text(encoding="utf-8"))
    code_tests_pass = all(tests.get("code_sha256", {}).get(path) == digest
                          for path, digest in contract.get("code_sha256", {}).items())
    test_log = Path(tests.get("log_path", "")) if tests.get("log_path") else None
    test_log_pass = bool(test_log and test_log.is_file() and sha256(test_log) == tests.get("log_sha256"))
    output_names = ["V4_MEASUREMENT_AGREEMENT.csv", "V4_RANKING_REVERSAL_CASEBOOK.csv",
                    "V4_DEGREE_SENSITIVITY.csv", "V4_NETWORK_DEPENDENCE.csv",
                    "V4_TEMPORAL_ROBUSTNESS.csv", "V4_FAMILY_SIMILARITY.csv", "V4_NETWORK_VARIANT_SCOPE.csv",
                    "V4_DEPENDENCY_MANIFEST.csv", "V4_DEPENDENCY_REFERENCES.csv",
                    "V4_BLOCKED_SELECTION_BIAS.md", "V4_SELECTION_BIAS.csv", "V4_SELECTION_BIAS_SUMMARY.json",
                     "V4_METHOD_CONSTRUCT_REVIEW.md", "V4_UNIT_FAILURES.csv", "V4_FALLACY_SCAN.json"]
    output_checks: dict[str, Any] = {}
    output_problem = False
    for name in output_names:
        path = V4 / name
        exists = path.exists()
        output_checks[name] = {"exists": exists, "sha256": sha256(path) if exists else None,
                               "bytes": path.stat().st_size if exists else None}
        if not exists:
            output_problem = True
    agreement_header, agreement_rows = _count_csv_rows(V4 / "V4_MEASUREMENT_AGREEMENT.csv") if (V4 / "V4_MEASUREMENT_AGREEMENT.csv").exists() else ([], 0)
    casebook_header, casebook_rows = _count_csv_rows(V4 / "V4_RANKING_REVERSAL_CASEBOOK.csv") if (V4 / "V4_RANKING_REVERSAL_CASEBOOK.csv").exists() else ([], 0)
    family_header, family_rows = _count_csv_rows(V4 / "V4_FAMILY_SIMILARITY.csv") if (V4 / "V4_FAMILY_SIMILARITY.csv").exists() else ([], 0)
    variant_header, variant_rows = _count_csv_rows(V4 / "V4_NETWORK_VARIANT_SCOPE.csv") if (V4 / "V4_NETWORK_VARIANT_SCOPE.csv").exists() else ([], 0)
    selection_header, selection_row_count = _count_csv_rows(V4 / "V4_SELECTION_BIAS.csv") if (V4 / "V4_SELECTION_BIAS.csv").exists() else ([], 0)
    selection_rows = read_csv(V4 / "V4_SELECTION_BIAS.csv") if (V4 / "V4_SELECTION_BIAS.csv").exists() else []
    selection_summary_path = V4 / "V4_SELECTION_BIAS_SUMMARY.json"
    selection_summary = json.loads(selection_summary_path.read_text(encoding="utf-8")) if selection_summary_path.exists() else {}
    fallacy_path = V4 / "V4_FALLACY_SCAN.json"
    fallacy_scan = json.loads(fallacy_path.read_text(encoding="utf-8")) if fallacy_path.exists() else {}
    selection_totals = next((r for r in selection_rows if r.get("dimension") == "OVERALL" and r.get("level") == "ALL"), {})
    required_agreement = {"comparison_id", "method_a", "method_b", "spearman_rho_best1", "kendall_tau_b_best1", "discordant_pairs", "weight_stratum"}
    schema_pass = required_agreement.issubset(set(agreement_header))
    family_schema_pass = {"family_a", "family_b", "family_relation", "method_pair_comparisons"}.issubset(set(family_header))
    variant_schema_pass = {"network_layer", "network_fingerprint_sha256", "weight_contract", "different_representations"}.issubset(set(variant_header))
    selection_schema_pass = {"dimension", "level", "accepted_cells", "effective_blocked_cells",
                             "selection_denominator_accepted_plus_blocked", "accepted_inclusion_rate",
                             "blocked_reason_family_counts"}.issubset(set(selection_header))
    selection_counts_pass = (selection_schema_pass and int(selection_totals.get("accepted_cells", -1)) == 2632
                             and int(selection_totals.get("effective_blocked_cells", -1)) == 7781
                             and int(selection_totals.get("selection_denominator_accepted_plus_blocked", -1)) == 10413
                             and selection_summary.get("status") == "VERIFIED_CELL_SELECTION_DISTRIBUTION__OUTCOME_BIAS_INCONCLUSIVE")
    report_path = V4 / "V4_FINAL_RESEARCH_REPORT_ZH.md"
    source_integrity = (preflight.get("status") == "PASS" and preflight.get("data_integrity_failures") == 0
                        and preflight.get("accepted_rows_resolved") == 2632
                        and preflight.get("reuse_rows_reconciled") == 275
                        and preflight.get("domain_dependency_failures") == 0)
    pilot_path = V4 / "V4_PILOT_RECEIPT.json"
    pilot = json.loads(pilot_path.read_text(encoding="utf-8")) if pilot_path.exists() else {"status": "MISSING"}
    checkpoint_dirs = list((V4 / "results" / "units").glob("unit_*"))
    checkpoint_docs = []
    for unit_dir in checkpoint_dirs:
        cp = unit_dir / "CHECKPOINT.json"
        if cp.exists():
            try:
                checkpoint_docs.append((unit_dir, json.loads(cp.read_text(encoding="utf-8"))))
            except (OSError, json.JSONDecodeError):
                checkpoint_docs.append((unit_dir, {}))
    pass_checkpoints = [(d, cp) for d, cp in checkpoint_docs if cp.get("status") == "PASS"]
    blocked_checkpoints = [(d, cp) for d, cp in checkpoint_docs if cp.get("status") != "PASS"]
    reproducibility = (len(checkpoint_docs) == run_summary.get("analysis_units", 0)
                       and all(_unit_checkpoint_valid(d, cp.get("unit_input_sha256", "")) for d, cp in pass_checkpoints)
                       and all(cp.get("status") in {"BLOCKED", "BLOCKED_RESOURCE"} for _, cp in blocked_checkpoints))
    unresolved = [r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT" and r.get("analysis_eligibility") != "PASS"]
    checks = {
        "canonical_input_hashes_and_queue_reconciliation": "PASS" if source_integrity else "FAIL",
        "accepted_result_and_receipt_hashes": "PASS" if source_integrity else "FAIL",
        "domain_dependency_hash_chain": "PASS" if source_integrity and preflight.get("domain_dependency_files_hashed", 0) > 0 else "FAIL",
        "historical_reuse_id_and_receipt_ledger_reconciliation": "PASS" if preflight.get("reuse_rows_reconciled") == 275 else "FAIL",
        "test_suite_and_small_graph_oracles": "PASS" if tests.get("status") == "PASS" and code_tests_pass and test_log_pass else "FAIL",
        "production_pilot_and_independent_crosscheck": "PASS" if pilot.get("status") == "PASS" and pilot.get("oracle_crosscheck", {}).get("status") == "PASS" else "FAIL",
        "output_schema": "PASS" if schema_pass else "FAIL",
        "family_similarity_schema": "PASS" if family_schema_pass else "FAIL",
        "network_variant_scope_schema": "PASS" if variant_schema_pass else "FAIL",
        "selection_bias_denominators_and_strata": "PASS" if selection_counts_pass else "FAIL",
        "temporal_sensitivity_strata": "PASS" if all(
            row.get("window_class") in {"ANNUAL", "ROLLING3", "ROLLING5", "POOLED"}
            for row in read_csv(V4 / "V4_TEMPORAL_ROBUSTNESS.csv")
        ) else "FAIL",
        "unit_checkpoint_hashes": "PASS" if reproducibility else "FAIL",
        "blocked_units_are_explicit": "PASS" if len(blocked_checkpoints) == run_summary.get("units_blocked", 0) else "FAIL",
        "report_data_consistency": "PENDING_REPORT_RENDER" if not report_path.exists() else "CHECK_AFTER_RENDER",
        "method_direction_coverage": "PARTIAL" if unresolved else "PASS",
        "clustering_community_status": "NEEDS_RESEARCH_REVIEW; no validated statistics/partition contract in frozen accepted inputs",
        "selection_bias_interpretation": selection_summary.get("status", "MISSING"),
        "selection_bias_rows": selection_row_count,
        "fallacy_scan": "PASS_WITH_LIMITATIONS" if fallacy_scan.get("status") == "DOCUMENTED_LIMITATIONS" and len(fallacy_scan.get("items", [])) == 11 else "FAIL",
        "analysis_units": {"total": run_summary.get("analysis_units"), "completed": run_summary.get("units_completed"),
                           "reused": run_summary.get("units_reused_verified"), "blocked": run_summary.get("units_blocked")},
    }
    hard_fail = (not source_integrity or tests.get("status") != "PASS" or not code_tests_pass or not test_log_pass
                 or pilot.get("status") != "PASS" or pilot.get("oracle_crosscheck", {}).get("status") != "PASS"
                 or not schema_pass or not family_schema_pass or not variant_schema_pass or not selection_counts_pass or not reproducibility or output_problem
                 or checks["fallacy_scan"] != "PASS_WITH_LIMITATIONS"
                 or checks["blocked_units_are_explicit"] != "PASS")
    status = "FAIL" if hard_fail else ("PARTIAL" if unresolved or run_summary.get("units_blocked", 0) else "PASS")
    receipt = {"schema": "shb-v4-automated-audit/1", "status": status, "created_utc": utc_now(),
               "benchmark_status_unchanged": "BENCHMARK_PARTIAL_WITH_BLOCKERS",
               "source_integrity_fail_closed": True, "checks": checks,
               "input_manifest_sha256": sha256(V4 / "V4_INPUT_MANIFEST.csv"),
               "source_manifest_sha256": sha256(V4 / "V4_SOURCE_MANIFEST.csv"),
               "output_checks": output_checks, "agreement_rows": agreement_rows, "casebook_rows": casebook_rows,
               "casebook_schema": casebook_header, "unresolved_accepted_rows": len(unresolved),
               "unresolved_method_ids": sorted({r.get("method_id", "") for r in unresolved}),
               "notes": ["PASS describes the automated checks, not mathematical equivalence or scientific approval.",
                         "PARTIAL preserves unmapped directions, construct review needs, and unit-level resource blockers."]}
    write_json(V4 / "V4_AUTOMATED_AUDIT_RECEIPT.json", receipt)
    return receipt


def _unit_input_digest(key: tuple[str, str, str], unit_records: list[dict[str, Any]]) -> str:
    cells = sorted((r["queue_id"], r["result_sha256_actual"], r["score_column"],
                    r["score_direction"], r["network_fingerprint_sha256"]) for r in unit_records)
    return hashlib.sha256(json.dumps({"key": key, "cells": cells}, sort_keys=True).encode()).hexdigest()


def _named_target_audit(targets: dict[str, dict[str, Any]]) -> dict[str, str]:
    if all(targets.get(name, {}).get("present") for name in ("B27J", "G02C")):
        status = "VERIFIED"
    else:
        status = "INCONCLUSIVE_TARGET_NOT_IN_COMMON_DEFINED_NODE_SET"
    return {
        "status": status,
        "interpretation": (
            "Named historical cases are reported only when both nodes occur in the common defined node set; "
            "absence does not invalidate the independent numerical pilot."
        ),
    }


def run_analysis(records: list[dict[str, Any]]) -> dict[str, Any]:
    _, _, _, relations = _mapping_tables()
    eligible = [r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"
                and r.get("analysis_eligibility") == "PASS" and r.get("grain") == "node"
                and r.get("score_direction") in {"DIRECT", "INVERSE"}
                and r.get("network_fingerprint_sha256") and r.get("cohort_fingerprint_sha256")]
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in eligible:
        key = (rec["canonical_layer"], rec["window_id"], rec["cohort_fingerprint_sha256"])
        groups[key].append(rec)
    units_root = V4 / "results" / "units"
    units_root.mkdir(parents=True, exist_ok=True)
    total = len(groups)
    progress_path = V4 / "RUNNER_PROGRESS.json"
    failures: list[dict[str, str]] = []
    ordered_groups = sorted(groups.items())
    reused_verified = 0

    for number, (key, unit_records) in enumerate(ordered_groups, start=1):
        unit_id = _unit_id(key)
        unit_dir = units_root / f"unit_{unit_id}"
        unit_dir.mkdir(parents=True, exist_ok=True)
        input_digest = _unit_input_digest(key, unit_records)
        checkpoint_path = unit_dir / "CHECKPOINT.json"
        previous: dict[str, Any] = {}
        if checkpoint_path.exists():
            try:
                previous = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise RuntimeError(f"unit checkpoint corrupt for {unit_id}") from exc
            if previous.get("unit_input_sha256") != input_digest:
                raise RuntimeError(f"unit input fingerprint changed for {unit_id}; frozen V4 unit not overwritten")
            if previous.get("status") == "PASS":
                if _unit_checkpoint_valid(unit_dir, input_digest):
                    reused_verified += 1
                    continue
                raise RuntimeError(f"completed unit output hash mismatch for {unit_id}; fail closed")
            if previous.get("status") == "BLOCKED":
                failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1],
                                 "reason": previous.get("reason", "BLOCKED")})
                continue
            if previous.get("status") not in {"BLOCKED_RESOURCE", "RUNNING"}:
                raise RuntimeError(f"unknown checkpoint state for {unit_id}: {previous.get('status')}")

        resource_resume_count = int(previous.get("resource_resume_count", 0))
        crash_recovery_count = int(previous.get("crash_recovery_count", 0))
        if previous.get("status") == "BLOCKED_RESOURCE":
            if resource_resume_count >= MAX_RESOURCE_RESUMES:
                reason = "RESOURCE_RESUME_ATTEMPT_LIMIT_REACHED"
                write_json(checkpoint_path, {**previous, "status": "BLOCKED", "reason": reason,
                                             "finished_utc": utc_now()})
                failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1], "reason": reason})
                continue
            resource_resume_count += 1
        if previous.get("status") == "RUNNING":
            crash_recovery_count += 1
            if crash_recovery_count > MAX_CRASH_RECOVERIES:
                reason = "CRASH_RECOVERY_ATTEMPT_LIMIT_REACHED"
                write_json(checkpoint_path, {**previous, "status": "BLOCKED", "reason": reason,
                                             "finished_utc": utc_now()})
                failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1], "reason": reason})
                continue
        attempt_count = int(previous.get("attempt_count", 0)) + 1
        gate_ok, gate_state = _wait_start_gate()
        if not gate_ok:
            reason = "RESOURCE_OR_SUPERVISOR_GATE_WAIT_EXPIRED"
            status = "BLOCKED" if resource_resume_count >= MAX_RESOURCE_RESUMES else "BLOCKED_RESOURCE"
            checkpoint = {"schema": "shb-v4-unit-checkpoint/1", "unit_id": unit_id,
                          "unit_key": list(key), "unit_input_sha256": input_digest,
                          "status": status, "reason": reason,
                          "attempt_count": int(previous.get("attempt_count", 0)),
                          "resource_resume_count": resource_resume_count,
                          "crash_recovery_count": crash_recovery_count,
                          "updated_utc": utc_now(), "gate_state": gate_state}
            write_json(checkpoint_path, checkpoint)
            failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1], "reason": reason})
            for rest_key, rest_records in ordered_groups[number:]:
                rest_id = _unit_id(rest_key)
                rest_dir = units_root / f"unit_{rest_id}"
                rest_dir.mkdir(parents=True, exist_ok=True)
                rest_digest = _unit_input_digest(rest_key, rest_records)
                blocked = {"schema": "shb-v4-unit-checkpoint/1", "unit_id": rest_id,
                           "unit_key": list(rest_key), "unit_input_sha256": rest_digest,
                           "status": "BLOCKED_RESOURCE", "reason": reason,
                           "attempt_count": 0, "resource_resume_count": 0,
                           "crash_recovery_count": 0, "updated_utc": utc_now()}
                _write_unstarted_blocked_checkpoint(rest_dir, blocked)
            break

        running = {"schema": "shb-v4-unit-checkpoint/1", "unit_id": unit_id,
                   "unit_key": list(key), "unit_input_sha256": input_digest, "status": "RUNNING",
                   "attempt_count": attempt_count, "resource_resume_count": resource_resume_count,
                   "crash_recovery_count": crash_recovery_count,
                   "retry_count": attempt_count - 1, "started_utc": utc_now(), "gate_state": gate_state}
        write_json(checkpoint_path, running)
        try:
            result = _execute_unit_bounded(key, unit_records, relations, unit_dir, attempt_count)
            if result["status"] == "PASS":
                output_hashes = result["outputs"]
                checkpoint = {**running, "status": "PASS", "finished_utc": utc_now(),
                              "runtime_seconds": result["runtime_seconds"],
                              "peak_rss_bytes": result["peak_rss_bytes"],
                              "source_cells": len(unit_records), "outputs": output_hashes}
                write_json(checkpoint_path, checkpoint)
            else:
                reason = result.get("reason", result["status"])
                status = "BLOCKED_RESOURCE" if result["status"] == "BLOCKED_RESOURCE" and resource_resume_count < MAX_RESOURCE_RESUMES else "BLOCKED"
                write_json(checkpoint_path, {**running, "status": status, "reason": reason,
                                             "finished_utc": utc_now(),
                                             "runtime_seconds": result.get("runtime_seconds"),
                                             "peak_rss_bytes": result.get("peak_rss_bytes")})
                failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1], "reason": reason})
        except Exception as exc:
            reason = f"{type(exc).__name__}:{exc}"
            write_json(checkpoint_path, {**running, "status": "BLOCKED", "reason": reason,
                                         "finished_utc": utc_now()})
            failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1], "reason": reason})

        write_json(progress_path, {"schema": "shb-v4-progress/1", "updated_utc": utc_now(),
                    "units_total": total, "last_unit": unit_id, "last_unit_group": list(key),
                    "failure_count": len(failures)})

    aggregate_counts = {}
    for filename in OUTPUT_KINDS.values():
        aggregate_counts[filename] = _aggregate_units(units_root, filename, V4 / filename)
    temporal_count = _write_temporal(V4 / "V4_MEASUREMENT_AGREEMENT.csv")
    family_count = _write_family_similarity(V4 / "V4_MEASUREMENT_AGREEMENT.csv")
    network_variant_count = _write_network_variant_scope(records)
    selection_summary = _write_blocked_selection(records)
    _write_method_review(records)

    pass_count = blocked_count = resource_blocked_count = resource_resume_available = 0
    failures = []
    for key, _ in ordered_groups:
        unit_id = _unit_id(key)
        unit_dir = units_root / f"unit_{unit_id}"
        try:
            checkpoint = json.loads((unit_dir / "CHECKPOINT.json").read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise RuntimeError(f"analysis unit has no valid final checkpoint: {unit_id}")
        if checkpoint.get("status") == "PASS":
            if not _unit_checkpoint_valid(unit_dir, _unit_input_digest(key, groups[key])):
                raise RuntimeError(f"unit output receipt verification failed: {unit_id}")
            pass_count += 1
        elif checkpoint.get("status") in {"BLOCKED", "BLOCKED_RESOURCE"}:
            blocked_count += 1
            if checkpoint.get("status") == "BLOCKED_RESOURCE":
                resource_blocked_count += 1
                if int(checkpoint.get("resource_resume_count", 0)) < MAX_RESOURCE_RESUMES:
                    resource_resume_available += 1
            failures.append({"unit_id": unit_id, "network_layer": key[0], "window_id": key[1],
                             "reason": checkpoint.get("reason", checkpoint["status"])})
        else:
            raise RuntimeError(f"analysis unit ended in unsupported state: {unit_id}:{checkpoint.get('status')}")
    write_csv(V4 / "V4_UNIT_FAILURES.csv", failures, ["unit_id", "network_layer", "window_id", "reason"])
    return {"eligible_cells": len(eligible), "analysis_units": total,
            "units_completed": pass_count, "units_reused_verified": reused_verified,
            "units_blocked": blocked_count, "units_blocked_resource": resource_blocked_count,
            "resource_resume_available": resource_resume_available, "aggregate_rows": aggregate_counts,
            "temporal_summary_rows": temporal_count, "family_similarity_rows": family_count,
            "network_variant_rows": network_variant_count, "selection_bias": selection_summary,
            "failures": failures}


def run_pilot(records: list[dict[str, Any]]) -> dict[str, Any]:
    pilot_started = time.monotonic()
    process = psutil.Process()
    available_ram_before = psutil.virtual_memory().available
    rss_before = process.memory_info().rss
    wanted = {"constraint_binary", "RSH_binary_sociocentric"}
    candidates = [r for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"
                  and r.get("analysis_eligibility") == "PASS" and r.get("method_id") in wanted
                  and r.get("canonical_layer") == "CPC_subclass_projection" and r.get("window_id") == "year_2017"]
    by_method = {r["method_id"]: r for r in candidates}
    missing = sorted(wanted - set(by_method))
    if missing:
        raise RuntimeError(f"required production pilot inputs not available: {missing}")
    a, b = by_method["constraint_binary"], by_method["RSH_binary_sociocentric"]
    if a["cohort_fingerprint_sha256"] != b["cohort_fingerprint_sha256"] or a["network_fingerprint_sha256"] != b["network_fingerprint_sha256"]:
        raise RuntimeError("B27J/G02C pilot methods are not bound to the same graph and cohort")
    _verify_record_bound_files(a)
    _verify_record_bound_files(b)
    fa, _ = _load_scores(a)
    fb, _ = _load_scores(b)
    frame = fa[["node_id", a["score_column"]]].merge(fb[["node_id", b["score_column"]]], on="node_id", how="inner", validate="one_to_one")
    frame = frame[np.isfinite(pd.to_numeric(frame[a["score_column"]], errors="coerce")) & np.isfinite(pd.to_numeric(frame[b["score_column"]], errors="coerce"))].copy()
    ids = frame["node_id"].astype(str).tolist()
    va = frame[a["score_column"]].to_numpy(dtype=np.float64)
    vb = frame[b["score_column"]].to_numpy(dtype=np.float64)
    metrics, rank_a, rank_b, exposure = compare_scores(ids, va, vb, a["score_direction"], b["score_direction"], TOP_FRACTION)
    positions = {node: i for i, node in enumerate(ids)}
    targets = {}
    for node in ["B27J", "G02C"]:
        if node not in positions:
            targets[node] = {"present": False}
            continue
        i = positions[node]
        targets[node] = {"present": True, "score_constraint": float(va[i]), "rank_constraint_best1": float(rank_a[i]),
                         "score_rsh": float(vb[i]), "rank_rsh_best1": float(rank_b[i]),
                         "relative_order_reversed": bool((rank_a[positions["B27J"]] - rank_a[positions["G02C"]]) *
                                                          (rank_b[positions["B27J"]] - rank_b[positions["G02C"]]) < 0)
                         if "B27J" in positions and "G02C" in positions else None}
    exact = exact_pair_counts(rank_a, rank_b)
    if int(exact["discordant_pairs"]) != int(metrics["discordant_pairs"]):
        raise RuntimeError("production pilot fast Kendall discordances disagree with the Fenwick oracle")
    scipy_tau = float(kendalltau(rank_a, rank_b, variant="b", method="asymptotic").statistic)
    if not math.isclose(float(metrics["kendall_tau_b"]), scipy_tau, rel_tol=0.0, abs_tol=1e-12):
        raise RuntimeError("production pilot Kendall tau-b disagrees with independent SciPy implementation")
    result = {
        "schema": "shb-v4-production-pilot/1", "status": "PASS", "run_utc": utc_now(),
        "synthetic_data_used": False, "source_kind": "ACCEPTED_PRODUCTION_RESULT_PARQUET",
        "queue_id_a": a["queue_id"], "queue_id_b": b["queue_id"],
        "input_manifest_sha256": sha256(V4 / "V4_INPUT_MANIFEST.csv"),
        "receipt_sha256_a": a["receipt_sha256_actual"], "receipt_sha256_b": b["receipt_sha256_actual"],
        "result_sha256_a": a["result_sha256_actual"], "result_sha256_b": b["result_sha256_actual"],
        "graph_fingerprint": a["network_fingerprint_sha256"], "cohort_fingerprint": a["cohort_fingerprint_sha256"],
        "common_defined_nodes": metrics["n_common_defined"], "b27j_g02c": targets,
        "named_target_audit": _named_target_audit(targets),
        "rank_metrics": {k: v for k, v in metrics.items() if k != "reversal_exposure"},
        "oracle_crosscheck": {"method": "Fenwick exact discordance oracle plus independent SciPy Kendall tau-b", "status": "PASS",
                              "discordant_pairs_fenwick": exact["discordant_pairs"], "discordant_pairs_compiled": metrics["discordant_pairs"]},
        "resource_usage": {
            "runtime_seconds": time.monotonic() - pilot_started,
            "available_ram_bytes_before": available_ram_before,
            "available_ram_bytes_after": psutil.virtual_memory().available,
            "process_rss_bytes_before": rss_before,
            "process_rss_bytes_after": process.memory_info().rss,
            "process_peak_working_set_bytes": int(getattr(process.memory_info(), "peak_wset", process.memory_info().rss)),
            "peak_measure": "Windows process peak working set; includes interpreter/bootstrap overhead",
            "limits": {"minimum_available_ram_bytes": MIN_AVAILABLE_RAM,
                       "max_unit_wall_seconds": MAX_UNIT_WALL_SECONDS, "max_group_rss_bytes": MAX_GROUP_RSS},
        },
    }
    write_json(V4 / "V4_PILOT_RECEIPT.json", result)
    return result


def _is_volatile_output(relative_path: str) -> bool:
    normalized = relative_path.replace("\\", "/")
    base = Path(normalized).name
    return (
        normalized in {
            "RUNNER_STATUS.json", "RUNNER_PROGRESS.json", "RUNNER_WAIT_STATE.json",
            "logs/v4_runner.jsonl", "state/v4_runner.lock",
        }
        or base == "v4_runner.lock"
        or normalized.startswith("logs/v4_runner.stdout.")
        or normalized.startswith("logs/v4_runner.stderr.")
    )


def _output_hash_manifest() -> list[dict[str, Any]]:
    rows = []
    for p in sorted(V4.rglob("*")):
        if not p.is_file() or p.name.endswith(".tmp") or p.name == "V4_OUTPUT_MANIFEST.csv":
            continue
        relative = str(p.relative_to(V4)).replace("\\", "/")
        if _is_volatile_output(relative):
            continue
        rows.append({"path": str(p.relative_to(V4)), "bytes": p.stat().st_size, "sha256": sha256(p)})
    return rows


def _final_report(records: list[dict[str, Any]], run_summary: dict[str, Any], pilot: dict[str, Any] | None, audit_status: str) -> None:
    agreement_path = V4 / "V4_MEASUREMENT_AGREEMENT.csv"
    casebook_path = V4 / "V4_RANKING_REVERSAL_CASEBOOK.csv"
    _, agreement_count = _count_csv_rows(agreement_path)
    _, casebook_count = _count_csv_rows(casebook_path)
    agreement = read_csv(agreement_path)
    target_rows = []
    with casebook_path.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("node_id") in {"B27J", "G02C"} and row.get("window_id") == "year_2017" and {row.get("method_a"), row.get("method_b")} == {"constraint_binary", "RSH_binary_sociocentric"}:
                target_rows.append(row)
    eligible_methods = {r["method_id"] for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT" and r.get("analysis_eligibility") == "PASS" and r.get("grain") == "node"}
    input_methods = {r["method_id"] for r in records if r.get("status") == "ACCEPTED_PRODUCTION_RESULT"}
    near = sum(r.get("empirical_near_rank_agreement") == "HIGH_EMPIRICAL_ONLY" for r in agreement)
    mathematical = sum(r.get("mathematical_equivalence") == "DOCUMENTED_DEFINITIONAL_RELATION" for r in agreement)
    yearly = sum(r.get("window_class") == "ANNUAL" for r in agreement)
    rolling = agreement_count - yearly
    preflight = json.loads((V4 / "V4_PREFLIGHT_RECEIPT.json").read_text(encoding="utf-8"))
    text = [
        "# Structural Hole Benchmark V4：量測差異分析報告",
        "",
        f"執行日期：2026-12-14。研究基準維持 `BENCHMARK_PARTIAL_WITH_BLOCKERS`；V4 為唯讀分析 sidecar，不增加或修改原 Benchmark Accepted cells。",
        "",
        "## 輸入與範圍",
        "",
        f"V3.4.1 Queue snapshot SHA-256 `{preflight['queue_sha256']}` 通過；逐筆驗證 {preflight['accepted_rows_resolved']:,} 個 Accepted Production receipts 與主要結果檔，{preflight['reuse_rows_reconciled']:,} 個歷史 Reuse ID 與 re-audit ledger 完全對上。歷史 Reuse 不併入新 vintage 主分析。",
        f"目前 Accepted 結果含 {len(input_methods)} 個 method IDs；其中 {len(eligible_methods)} 個有已綁定輸出欄位、方向且為 node grain，可進入方向性排名比較。其餘方法保留在 `V4_METHOD_BINDING_AUDIT.csv`，不推測方向。",
        "",
        "比較只在同一 cohort、網絡層級、窗口、共同 node IDs，以及完全相同 network fingerprint 的同圖同權重結果之間進行。若為投影網絡的已聲明 binary/count/fractional 正共現變體，則另標 `SAME_EDGE_SUPPORT_CROSS_WEIGHT`；不同表徵不混成同一估計量。分數方向沿用凍結的 R12 對照，並列以平均名次處理；undefined/null 不轉成 0。",
        "",
        "## RQ1：方法排名一致性",
        "",
        f"V4 產生 {agreement_count:,} 組比較，其中年度窗口 {yearly:,} 組、Rolling/Pooled 敏感度窗口 {rolling:,} 組。Spearman、Kendall tau-b、inclusive-tie top-decile Jaccard、排名位移與反轉率均可在 `V4_MEASUREMENT_AGREEMENT.csv` 逐列追查。",
        f"依預先凍結門檻（rho≥{NEAR_RHO:.2f}、tau-b≥{NEAR_TAU:.2f}、top-decile Jaccard≥{NEAR_TOP_JACCARD:.2f}）有 {near:,} 組標記為經驗上的高排名一致；其中 {mathematical:,} 組另有來源明確記錄的定義關係。高度相關不代表公式或構念等價。未做顯著性檢定；多重方法配對僅作描述。",
        "這些係數與反轉率是已接受輸出中共同定義節點的描述性全量統計，沒有抽樣標準誤；跨專利母體的推論仍受 Accepted/Blocked 選擇限制。",
        "",
        "## RQ2：排名反轉",
        "",
        f"全體反轉次數以 Kendall tau-b 的 tie-adjusted O(n log n) 演算法計算，並以獨立 Fenwick 小圖 oracle 驗證。Casebook 有 {casebook_count:,} 列；節點數不超過 5,000 時為全體精確反轉暴露，較大網絡採固定 SHA-256 種子與 Degree 五分位及缺失層分層樣本，僅代表樣本內的節點案例。",
        "",
        f"2017 CPC Subclass 的 Constraint–RSH 目標檢查：Pilot receipt 為 `{pilot['status'] if pilot else 'NOT_RUN'}`；命名節點對照狀態為 `{pilot.get('named_target_audit', {}).get('status', 'NOT_REPORTED') if pilot else 'NOT_RUN'}`。只有 B27J/G02C 都在共同定義節點集合時才報告個別名次與相對次序；若與交接報告歷史名次不同，V4 保留重算值，不強制重現舊數字。Casebook target rows：{len(target_rows)}。",
        "",
        "## RQ3：Degree 與網絡依賴",
        "",
        f"Degree 依賴表有 {_count_csv_rows(V4 / 'V4_DEGREE_SENSITIVITY.csv')[1]:,} 列；網絡依賴表有 {_count_csv_rows(V4 / 'V4_NETWORK_DEPENDENCE.csv')[1]:,} 列，包含方法自身輸出的 degree、global graph density、isolate share 與同圖不同權重比較。Global density 只由已驗證的 node/edge counts 計算，不稱作 local density。",
        f"網絡變體清冊有 {_count_csv_rows(V4 / 'V4_NETWORK_VARIANT_SCOPE.csv')[1]:,} 列。Same Graph/Same Weight 與投影層內符合契約的 Cross Weight 分開標記；不同網絡層、節點母體或表徵保持分層，不直接合併分數。Local density、global clustering 與 community modularity 標記為 `NEEDS_RESEARCH_REVIEW`：凍結輸入沒有可直接核對的統計量公式與 community partition 契約，因此不推測其數值。此處只呈現描述性關聯，不作因果解讀。",
        "",
        "## RQ4：時間穩健性與選擇偏差",
        "",
        f"年度結果為主要分析；Rolling3、Rolling5、Pooled 僅為敏感度。時間穩健性摘要 {_count_csv_rows(V4 / 'V4_TEMPORAL_ROBUSTNESS.csv')[1]:,} 列；方法家族摘要 {_count_csv_rows(V4 / 'V4_FAMILY_SIMILARITY.csv')[1]:,} 列。重疊窗口不可視為獨立觀測。Blocked selection limits 與 blocker 分布見 `V4_BLOCKED_SELECTION_BIAS.md`。",
        "接受結果是具異質 gate 的選擇樣本；沒有已驗證的 inclusion-probability 模型，因此不做未經支持的 selection correction，也不推論到 7,781 個有效 Blocked cells。",
        "",
        "## 結果計算與實質解讀",
        "",
        "報表中的相關係數、tau-b、反轉數、名次及分層納入率是從已驗收結果實際計算的描述性數值。它們尚未構成經研究者裁定的構念效度或因果研究結論。方法構念解讀、clustering/community 及未映射方向的方法維持 `NEEDS_RESEARCH_REVIEW` 或 `INCONCLUSIVE`。",
        "",
        "## 解讀偏誤檢查",
        "",
        "`V4_FALLACY_SCAN.json` 記錄 11 類解讀風險與殘餘限制：Simpson、ecological、Berkson/collider、base-rate、regression-to-mean、survivorship/selection、look-elsewhere、多重比較、garden-of-forking-paths、correlation/causation、reverse causality，以及重疊窗口依賴。這是解讀限制清單，不是消除偏誤的證明。",
        "",
        "## 品質與執行狀態",
        "",
        f"Preflight：`{preflight['status']}`；分析單位 {run_summary.get('analysis_units', 0)}，完成 {run_summary.get('units_completed', 0)}，雜湊一致後續用 {run_summary.get('units_reused_verified', 0)}，Blocked {run_summary.get('units_blocked', 0)}。自動稽核：`{audit_status}`。",
        f"單位失敗和資源限制見 `V4_UNIT_FAILURES.csv`；逐單位 checkpoint 和輸入 SHA 於 `results/units/`。",
        "",
        "## 研究判決",
        "",
        "- **VERIFIED**：Queue、Accepted/Reuse ledger reconciliation、已納入結果 receipt/result SHA、rank/tie 計算與輸出一致性；只有明確映射的 node-level 分數進入比較。",
        "- **EXPLORATORY**：方法間經驗相關、反轉頻率、Degree/網絡與時間窗差異；只描述已接受且可比的樣本。",
        "- **INCONCLUSIVE**：未具 direction mapping 的新方法、SHCE 參數變體的方向/構念比較，以及 clustering/community 對 disagreement 的完整分析。",
        "- **BLOCKED**：V3.4.1 的有效 Blocked cells 仍為 7,781；V4 不清除任何 blocker。",
        "",
        "V4 自動分析完成不改變原 Benchmark 狀態：仍為 `BENCHMARK_PARTIAL_WITH_BLOCKERS`，不是 `BENCHMARK_COMPLETE`。",
        "",
    ]
    (V4 / "V4_FINAL_RESEARCH_REPORT_ZH.md").write_text("\n".join(text), encoding="utf-8")


def run_full() -> dict[str, Any]:
    records, summary = load_verified_preflight_manifest()
    pilot_path = V4 / "V4_PILOT_RECEIPT.json"
    pilot = json.loads(pilot_path.read_text(encoding="utf-8")) if pilot_path.exists() else None
    if not pilot or pilot.get("status") != "PASS":
        raise RuntimeError("V4 production batch is gated on a PASS production pilot")
    if pilot.get("input_manifest_sha256") != sha256(V4 / "V4_INPUT_MANIFEST.csv"):
        raise RuntimeError("V4 pilot does not bind the current verified input manifest")
    run_summary = run_analysis(records)
    write_json(V4 / "V4_FALLACY_SCAN.json", {
        "schema": "shb-v4-fallacy-scan/1", "status": "DOCUMENTED_LIMITATIONS",
        "scope": "descriptive measurement agreement, rank reversal, network dependence, time-window sensitivity, and cell selection composition",
        "items": FALLACY_SCAN_ITEMS,
    })
    audit = _automated_audit(records, run_summary)
    _final_report(records, run_summary, pilot, audit["status"])
    audit["report_sha256"] = sha256(V4 / "V4_FINAL_RESEARCH_REPORT_ZH.md")
    report_text = (V4 / "V4_FINAL_RESEARCH_REPORT_ZH.md").read_text(encoding="utf-8")
    agreement_rows = _count_csv_rows(V4 / "V4_MEASUREMENT_AGREEMENT.csv")[1]
    audit["checks"]["report_data_consistency"] = "PASS" if (
        f"{agreement_rows:,} 組比較" in report_text
        and f"分析單位 {run_summary.get('analysis_units', 0)}" in report_text
        and "BENCHMARK_PARTIAL_WITH_BLOCKERS" in report_text
    ) else "FAIL"
    if audit["checks"]["report_data_consistency"] == "FAIL":
        audit["status"] = "FAIL"
    write_json(V4 / "V4_AUTOMATED_AUDIT_RECEIPT.json", audit)
    output_rows = _output_hash_manifest()
    write_csv(V4 / "V4_OUTPUT_MANIFEST.csv", output_rows, ["path", "bytes", "sha256"])
    return {"p0": summary, "run": run_summary, "audit_status": audit["status"],
            "output_manifest_sha256": sha256(V4 / "V4_OUTPUT_MANIFEST.csv")}


def main() -> int:
    V4.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[1] if len(sys.argv) > 1 else "preflight"
    try:
        if mode == "preflight":
            _, summary = build_input_manifest()
            print(json.dumps({"status": "PASS", **summary}, ensure_ascii=False))
            return 0
        if mode == "pilot":
            records, summary = load_verified_preflight_manifest()
            available_ram = psutil.virtual_memory().available
            if available_ram < MIN_AVAILABLE_RAM:
                raise MemoryError(f"available RAM {available_ram} below 8 GiB pilot gate")
            result = run_pilot(records)
            print(json.dumps({"status": "PASS", "preflight": summary, "pilot": result}, ensure_ascii=False))
            return 0
        if mode == "run":
            result = run_full()
            print(json.dumps(result, ensure_ascii=False))
            return 0
        raise ValueError("usage: v4_pipeline.py preflight|pilot|run")
    except Exception as exc:
        error = {"status": "FAIL", "mode": mode, "error": f"{type(exc).__name__}: {exc}", "failed_utc": utc_now()}
        target = V4 / ("V4_PREFLIGHT_FAILURE.json" if mode == "preflight" else f"V4_{mode.upper()}_FAILURE.json")
        write_json(target, error)
        print(json.dumps(error, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
