"""Register CPC subclass JS7 terms and decomposition diagnostics."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = HERE.parents[1]
LEDGER = REV / "METHOD_VARIANT_LAYER_STATUS.csv"
RESULT = HERE / "JS7_CPC_SUBCLASS_RECEIPT.json"
OUT = HERE / "METHOD_STATUS_UPDATE_RECEIPT.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    result = json.loads(RESULT.read_text(encoding="utf-8"))
    if result.get("status") != "PASS_FULL_2016_CPC_SUBCLASS_BINARY_AND_COUNT_JS7_O1":
        raise ValueError("CPC subclass JS7 receipt is not PASS_FULL")
    updates = {
        "JS_seven_binary_O1": "Exact seven-term O=1 decomposition for all 665 CPC subclass symbols; cubic oracle checks and constraint reconstruction passed.",
        "JS_seven_count_O1": "Exact count-weighted seven-term O=1 decomposition for all 665 CPC subclass symbols; cubic oracle checks and constraint reconstruction passed.",
        "dyadic_component": "T1-T3 components computed for CPC subclass binary and count-weighted graphs; O=1 makes T3 identically zero.",
        "triadic_quadratic_components": "T4-T7 components computed for CPC subclass binary and count-weighted graphs; sums reconstruct constraint.",
        "covariance_variance_attribution": "Full T1-T7 population covariance matrices computed for nonisolates and degree>=2, binary and count-weighted; descriptive signed attribution only.",
        "inverse_degree_effect": "T1 inverse-degree term and its covariance attribution computed for binary and count-weighted CPC subclass graphs.",
        "tie_concentration_effect": "T2/T3 terms computed for binary and count-weighted CPC subclass graphs; T3 is zero under O=1.",
    }
    with LEDGER.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields, rows = reader.fieldnames, list(reader)
    changed = []
    for row in rows:
        if row["layer"] == "CPC_subclass_projection" and row["method"] in updates:
            if row["status"] != "NOT_STARTED":
                raise ValueError(f"Unexpected prior status for {row['method']}: {row['status']}")
            before = {k: row[k] for k in ("status", "evidence", "reason", "evidence_exists")}
            row["status"] = "PASS_FULL"
            row["evidence"] = "cpc/subclass_js7/JS7_CPC_SUBCLASS_RECEIPT.json"
            row["reason"] = updates[row["method"]]
            row["evidence_exists"] = "True"
            changed.append({"method": row["method"], "before": before, "after": {k: row[k] for k in before}})
    if {x["method"] for x in changed} != set(updates):
        raise ValueError(f"Expected seven JS7-related method rows, changed {len(changed)}")
    tmp = LEDGER.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(LEDGER)
    receipt = {
        "status": "PASS_CPC_SUBCLASS_JS7_METHOD_STATUS_REGISTRATION",
        "ledger_sha256": sha(LEDGER),
        "result_receipt_sha256": sha(RESULT),
        "changed_rows": changed,
        "uncomputed": ["fractional-weighted JS7", "CPC subgroup-code JS7", "native CPC two-mode decomposition"],
    }
    OUT.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
