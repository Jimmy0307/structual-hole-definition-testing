"""Read-only re-hash of the official ODP raw archives listed in the intake inventory.

Usage: python -B verify_raw_inputs.py <inventory_csv> <out_csv>
Writes one row per archive: expected vs actual sha256 and bytes. Never modifies inputs.
"""
import csv
import hashlib
import os
import sys
import time


def sha256_file(path, chunk=8 * 1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def main(inventory_csv, out_csv):
    with open(inventory_csv, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    out = []
    for row in rows:
        path = row["path"]
        exists = os.path.isfile(path)
        rec = {
            "filename": row["filename"],
            "path": path,
            "exists_now": exists,
            "expected_bytes": row["bytes"],
            "actual_bytes": os.path.getsize(path) if exists else "",
            "uncompressed_bytes": row.get("uncompressed_bytes", ""),
            "expected_sha256": row["sha256"],
            "actual_sha256": "",
            "hash_seconds": "",
            "status": "MISSING",
        }
        if exists:
            t0 = time.time()
            rec["actual_sha256"] = sha256_file(path)
            rec["hash_seconds"] = round(time.time() - t0, 1)
            ok = rec["actual_sha256"] == row["sha256"] and str(rec["actual_bytes"]) == row["bytes"]
            rec["status"] = "PASS_SHA256_MATCH" if ok else "FAIL_SHA256_OR_SIZE_MISMATCH"
        out.append(rec)
        print(rec["filename"], rec["status"], flush=True)
    with open(out_csv, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(out[0].keys()))
        writer.writeheader()
        writer.writerows(out)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: verify_raw_inputs.py <inventory_csv> <out_csv>")
    main(sys.argv[1], sys.argv[2])
