"""Register only completed CPC subclass weighted Burt core variants."""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REV = HERE.parents[1]
LEDGER = REV / "METHOD_VARIANT_LAYER_STATUS.csv"
RESULT_RECEIPT = HERE / "CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json"
OUTPUT_RECEIPT = HERE / "METHOD_STATUS_UPDATE_RECEIPT.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    receipt = json.loads(RESULT_RECEIPT.read_text(encoding="utf-8"))
    if receipt.get("status") != "PASS_FULL_2016_CPC_SUBCLASS_COUNT_AND_FRACTIONAL_WEIGHTED_BURT_CORE":
        raise ValueError("Weighted CPC subclass result receipt is not PASS_FULL")
    if receipt.get("independent_sparse_reference_parity", {}).keys() != {
        "count", "fractional_per_patent_1_over_s_minus_1"
    }:
        raise ValueError("Both weighted variants need saved sparse-reference parity")

    with LEDGER.open("r", newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        rows = list(reader)
    targets = {
        "constraint_count": "Co-assignment count weighted Burt constraint computed for all 665 CPC subclass symbols; sparse reference parity is in the result receipt. JS7 remains NOT_RUN.",
        "constraint_fractional": "Per-patent fractional weighted Burt constraint computed for all 665 CPC subclass symbols; sparse reference parity is in the result receipt. JS7 remains NOT_RUN.",
        "effective_size_weighted": "Count and fractional weighted effective size and derived efficiency computed for all 665 CPC subclass symbols; sparse reference parity is in the result receipt.",
    }
    changed = []
    for row in rows:
        if row["layer"] == "CPC_subclass_projection" and row["method"] in targets:
            if row["status"] != "NOT_STARTED":
                raise ValueError(f"Unexpected prior status for {row['method']}: {row['status']}")
            old = {k: row[k] for k in ("status", "evidence", "reason", "evidence_exists")}
            row["status"] = "PASS_FULL"
            row["evidence"] = "cpc/subclass_weighted/CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json"
            row["reason"] = targets[row["method"]]
            row["evidence_exists"] = "True"
            changed.append({"method": row["method"], "before": old, "after": {k: row[k] for k in old}})
    if {x["method"] for x in changed} != set(targets):
        raise ValueError(f"Expected exactly three CPC subclass method rows; changed={changed}")

    tmp = LEDGER.with_suffix(".csv.tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(LEDGER)
    out = {
        "status": "PASS_TARGETED_CPC_SUBCLASS_WEIGHTED_STATUS_REGISTRATION",
        "ledger": LEDGER.name,
        "ledger_sha256": sha(LEDGER),
        "result_receipt_sha256": sha(RESULT_RECEIPT),
        "changed_rows": changed,
        "unchanged_claims": ["JS7 remains NOT_STARTED", "CPC subgroup layer statuses unchanged", "native two-mode statuses unchanged"],
    }
    OUTPUT_RECEIPT.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
