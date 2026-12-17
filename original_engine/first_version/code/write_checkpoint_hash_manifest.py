"""Write an additive hash manifest for the 2026-12-04 checkpoint only."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

REV = Path(__file__).resolve().parent
SUB = REV / "cpc" / "subclass_weighted"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    result_receipt_path = SUB / "CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json"
    result_receipt = json.loads(result_receipt_path.read_text(encoding="utf-8"))
    entries: dict[str, str] = {}

    for relative in result_receipt["source_hashes"]:
        entries["cpc/subclass/" + {
            "incidence": "incidence_csr.npz",
            "count_projection": "projection_weighted_csr.npz",
            "binary_projection": "projection_binary_csr.npz",
            "labels": "entity_labels.parquet",
            "binary_core": "NODE_LEVEL_METRIC_COMPARISON.parquet",
        }[relative]] = "input source"
    for relative in result_receipt["output_hashes"]:
        entries["cpc/subclass_weighted/" + relative] = "weighted result"
    entries["cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json"] = "execution receipt"
    entries["cpc/subclass_weighted/run_subclass_weighted.py"] = "reproducible computation"
    entries["cpc/subclass_weighted/register_method_status.py"] = "status registration"
    entries["cpc/subclass_weighted/METHOD_STATUS_UPDATE_RECEIPT.json"] = "status update receipt"
    entries["cpc/subclass_weighted/projection_fractional_csr.npz"] = "fractional projection checkpoint"
    for ckpt in sorted((SUB / "checkpoints").glob("*/*.parquet")):
        entries[ckpt.relative_to(REV).as_posix()] = "node checkpoint"
    for ckpt in sorted((SUB / "checkpoints").glob("*/CHECKPOINT.json")):
        entries[ckpt.relative_to(REV).as_posix()] = "checkpoint progress receipt"
    js7 = REV / "cpc" / "subclass_js7"
    for relative, role in {
        "JS7_BINARY_NODE_LEVEL.parquet": "binary JS7 node scores",
        "JS7_COUNT_NODE_LEVEL.parquet": "count-weighted JS7 node scores",
        "JS7_FRACTIONAL_NODE_LEVEL.parquet": "fractional-weighted JS7 node scores",
        "JS7_COVARIANCE_AUDIT.csv": "V1 population covariance matrices",
        "JS7_COVARIANCE_AUDIT_V2.csv": "three-variant population covariance matrices",
        "JS7_BINARY_VS_COUNT_COMPARISON.csv": "V1 binary-count term comparison",
        "JS7_BINARY_VS_WEIGHTED_COMPARISON.csv": "binary-count-fractional term comparison",
        "JS7_CPC_SUBCLASS_RECEIPT.json": "current receipt at legacy path",
        "JS7_CPC_SUBCLASS_RECEIPT_V2.json": "authoritative three-variant JS7 receipt",
        "run_subclass_js7.py": "reproducible JS7 computation",
        "register_js7_status.py": "JS7 status registration",
        "register_js7_fractional_status.py": "fractional JS7 status registration",
        "METHOD_STATUS_UPDATE_RECEIPT.json": "V1 status receipt containing prior receipt hash",
        "METHOD_STATUS_UPDATE_RECEIPT_V2.json": "fractional JS7 status registration receipt",
        "METHOD_STATUS_UPDATE_RECEIPT_V3.json": "refreshed status receipt for final V2 result hash",
        "REFERENCE_VALIDATION_NOTE_20261204.md": "V1 JS7 validation note",
        "REFERENCE_VALIDATION_NOTE_V2_20261204.md": "three-variant JS7 and receipt lineage note",
    }.items():
        entries[f"cpc/subclass_js7/{relative}"] = role
    for ckpt in sorted((js7 / "checkpoints_v1").glob("*/*")):
        if ckpt.is_file():
            entries[ckpt.relative_to(REV).as_posix()] = "JS7 node checkpoint or metadata"
    entries["cpc/subclass_weighted/JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204.json"] = "superseded preflight with original reference-loop label"
    entries["cpc/subclass_weighted/JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204_V2.json"] = "corrected CPC subclass JS7 resource preflight"
    entries["cpc/subclass_weighted/preflight_js7_subclass.py"] = "original preflight script"
    entries["cpc/subclass_weighted/preflight_js7_subclass_v2.py"] = "corrected preflight script"

    other = {
        "build_2016_status_and_comparison.py": "status and comparison builder",
        "STATUS_AND_COMPARISON_CATALOG_RECEIPT_20261204.json": "catalog receipt",
        "METHOD_VARIANT_LAYER_STATUS.csv": "method-layer ledger",
        "03_2016_BENCHMARK_STATUS.csv": "2016 status ledger",
        "04_ALL_METRIC_COMPARISON.csv": "available comparison catalog",
        "01_FINAL_MEASUREMENT_CONTRACT.md": "frozen measurement contract",
        "MEASUREMENT_CONTRACT_V1.0_STATUS_ADDENDUM_20261204.md": "additive contract status note",
        "FORMULA_SOURCE_AUDIT_20261204.md": "formula-source audit",
        "06_CPC_FULL_GRAPH_RESULTS.md": "CPC report",
        "cpc/subclass_weighted/REFERENCE_VALIDATION_NOTE_20261204.md": "reference-check correction and validation note",
        "cpc/subclass_js7/REFERENCE_VALIDATION_NOTE_20261204.md": "JS7 formula and oracle validation note",
        "cpc/subclass_js7/REFERENCE_VALIDATION_NOTE_V2_20261204.md": "three-variant JS7 validation and receipt lineage note",
        "13_METHOD_RANKING_AND_CONSTRUCT_VALIDITY.md": "construct-validity report",
        "00_FINAL_BENCHMARK_VERDICT_ZH.md": "current verdict",
        "CURRENT_STATUS_20261204.md": "current checkpoint status",
        "cpc/JS7_RESOURCE_PREFLIGHT_20261204.json": "unrun CPC subgroup JS7 resource preflight",
    }
    entries.update(other)

    rows = []
    for relative, role in sorted(entries.items()):
        path = REV / Path(relative)
        if not path.is_file():
            raise FileNotFoundError(f"Manifest entry is missing: {relative}")
        rows.append({"relative_path": relative, "sha256": sha(path), "size_bytes": path.stat().st_size, "role": role})

    # Verify that the result receipt still binds every measured input and output.
    for key, filename in {
        "incidence": "cpc/subclass/incidence_csr.npz",
        "count_projection": "cpc/subclass/projection_weighted_csr.npz",
        "binary_projection": "cpc/subclass/projection_binary_csr.npz",
        "labels": "cpc/subclass/entity_labels.parquet",
        "binary_core": "cpc/subclass/NODE_LEVEL_METRIC_COMPARISON.parquet",
    }.items():
        if sha(REV / filename) != result_receipt["source_hashes"][key]:
            raise ArithmeticError(f"Source hash mismatch: {filename}")
    for filename, expected in result_receipt["output_hashes"].items():
        if sha(SUB / filename) != expected:
            raise ArithmeticError(f"Output hash mismatch: {filename}")

    js7_receipt_path = REV / "cpc" / "subclass_js7" / "JS7_CPC_SUBCLASS_RECEIPT_V2.json"
    js7_receipt = json.loads(js7_receipt_path.read_text(encoding="utf-8"))
    js7_sources = {
        "binary_projection": "cpc/subclass/projection_binary_csr.npz",
        "count_projection": "cpc/subclass/projection_weighted_csr.npz",
        "fractional_projection": "cpc/subclass_weighted/projection_fractional_csr.npz",
        "labels": "cpc/subclass/entity_labels.parquet",
        "binary_core": "cpc/subclass/NODE_LEVEL_METRIC_COMPARISON.parquet",
        "count_core": "cpc/subclass_weighted/CPC_SUBCLASS_COUNT_WEIGHTED_CORE.parquet",
        "fractional_core": "cpc/subclass_weighted/CPC_SUBCLASS_FRACTIONAL_PER_PATENT_1_OVER_S_MINUS_1_WEIGHTED_CORE.parquet",
    }
    for key, relative in js7_sources.items():
        if sha(REV / relative) != js7_receipt["source_hashes"][key]:
            raise ArithmeticError(f"JS7 input hash mismatch: {relative}")
    for meta in js7_receipt["independent_cubic_oracle"].values():
        if sha(js7 / meta["node_output"]) != meta["node_output_sha256"]:
            raise ArithmeticError(f"JS7 node output hash mismatch: {meta['node_output']}")
    if sha(js7 / js7_receipt["covariance_audit"]) != js7_receipt["covariance_output_sha256"]:
        raise ArithmeticError("JS7 covariance output hash mismatch")
    if sha(js7 / js7_receipt["binary_vs_weighted_comparison"]) != js7_receipt["comparison_output_sha256"]:
        raise ArithmeticError("JS7 binary-vs-weighted comparison hash mismatch")

    manifest = REV / "CHECKPOINT_HASH_MANIFEST_20261204.csv"
    fields = ["relative_path", "sha256", "size_bytes", "role"]
    with manifest.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    receipt = {
        "status": "PASS_ADDITIVE_20261204_CHECKPOINT_HASH_MANIFEST",
        "scope": "This continuation checkpoint only; not a final whole-benchmark manifest.",
        "entry_count": len(rows),
        "manifest": manifest.name,
        "manifest_sha256": sha(manifest),
        "result_receipt_sha256": sha(result_receipt_path),
        "js7_result_receipt_sha256": sha(js7_receipt_path),
        "verified_result_source_hashes": result_receipt["source_hashes"],
        "verified_result_output_hashes": result_receipt["output_hashes"],
        "script_sha256": sha(Path(__file__)),
    }
    receipt_path = REV / "CHECKPOINT_HASH_MANIFEST_RECEIPT_20261204.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
