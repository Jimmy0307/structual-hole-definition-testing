"""Add the newly completed fractional CPC subclass JS7 variant to the ledger."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = HERE.parents[1]
LEDGER = REV / "METHOD_VARIANT_LAYER_STATUS.csv"
RESULT = HERE / "JS7_CPC_SUBCLASS_RECEIPT_V2.json"
OUT = HERE / "METHOD_STATUS_UPDATE_RECEIPT_V3.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    expected = "PASS_FULL_2016_CPC_SUBCLASS_BINARY_COUNT_AND_FRACTIONAL_JS7_O1"
    if result.get("status") != expected or not any("fractional" in v for v in result.get("variants", [])):
        raise ValueError("Comprehensive three-variant CPC subclass JS7 receipt is not ready")
    with LEDGER.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    changed = []
    already_added = False
    for row in rows:
        if row["layer"] != "CPC_subclass_projection":
            continue
        if row["method"] == "JS_seven_fractional_O1":
            already_added = True
            if row["status"] != "PASS_FULL":
                raise ValueError(f"Unexpected fractional JS7 status: {row['status']}")
            old = row["evidence"]
            row["evidence"] = "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json"
            row["reason"] = "Fractional 1/(subclass_count-1) weighted seven-term O=1 decomposition for all 665 symbols; cubic oracle and reconstruction passed."
            row["evidence_exists"] = "True"
            changed.append({"method": row["method"], "old_evidence": old, "new_evidence": row["evidence"]})
        if row["method"] in {
            "JS_seven_binary_O1", "JS_seven_count_O1", "dyadic_component",
            "triadic_quadratic_components", "covariance_variance_attribution",
            "inverse_degree_effect", "tie_concentration_effect",
        }:
            if row["status"] != "PASS_FULL":
                raise ValueError(f"Unexpected JS7 ledger status for {row['method']}: {row['status']}")
            old = row["evidence"]
            row["evidence"] = "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json"
            changed.append({"method": row["method"], "old_evidence": old, "new_evidence": row["evidence"]})
    if not already_added:
        rows.append({
            "family": "F02", "method": "JS_seven_fractional_O1",
            "layer": "CPC_subclass_projection", "status": "PASS_FULL",
            "evidence": "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT_V2.json",
            "reason": "Fractional 1/(subclass_count-1) weighted seven-term O=1 decomposition for all 665 symbols; cubic oracle and reconstruction passed.",
            "evidence_exists": "True", "window": "2016 unless explicitly stated",
        })
    tmp = LEDGER.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(LEDGER)
    receipt = {
        "status": "PASS_CPC_SUBCLASS_FRACTIONAL_JS7_STATUS_REGISTRATION",
        "ledger_sha256": sha(LEDGER), "result_receipt_sha256": sha(RESULT),
        "updated_evidence_rows": changed,
        "registered_method_layer_row": "F02/JS_seven_fractional_O1/CPC_subclass_projection/PASS_FULL",
        "uncomputed": ["CPC subgroup-code JS7", "native CPC two-mode decomposition"],
    }
    OUT.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
