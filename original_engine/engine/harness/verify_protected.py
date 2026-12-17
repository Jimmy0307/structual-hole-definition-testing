"""Read-only integrity check of the protected baseline (175 items), P0 final manifest (2,132 files) and P1 V3C addendum
manifest. Writes a JSON receipt; never modifies any checked file.

Usage: "C:\\Program Files\\Python314\\python.exe" -B harness\\verify_protected.py --out evidence\\PROTECTED_INTEGRITY_<tag>.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import time
from pathlib import Path

E = Path(r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203"
         r"\implementation_inventory_20261204\offline_engineering_20261207")
PROTECTED_CSV = E.parent / "closure_20261207_data_preflight" / "PROTECTED_ARTIFACT_RECHECK_20261207.csv"
PROTECTED_BASE = E.parent.parent  # revision_20261203
MANIFESTS = {
    "P0": E / "p0_execution_unlock_20261207" / "P0_FINAL_SHA256_MANIFEST.json",
    "P1_V3C_ADDENDUM": E / "p1_multi_method_expansion_20261207" / "P1_FINAL_SHA256_MANIFEST_V3C_ADDENDUM.json",
}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check_manifest(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    root = Path(data.get("sidecar_root", path.parent))
    missing, mismatch = [], []
    for rec in data["files"]:
        p = Path(rec["path"])
        if not p.is_absolute():
            p = root / p
        if not p.exists():
            missing.append(str(p))
        elif sha256(p) != rec["sha256"]:
            mismatch.append(str(p))
    return {"manifest": str(path), "manifest_sha256": sha256(path), "files": len(data["files"]),
            "missing": len(missing), "mismatch": len(mismatch), "examples": (missing + mismatch)[:10]}


def check_protected() -> dict:
    rows = list(csv.DictReader(PROTECTED_CSV.open(encoding="utf-8-sig", newline="")))
    path_col = next(c for c in rows[0] if "path" in c.lower())
    sha_col = next(c for c in rows[0] if "sha256" in c.lower())
    bad = []
    for r in rows:
        p = Path(r[path_col])
        if not p.is_absolute():
            p = PROTECTED_BASE / p  # paths in the protected CSV are relative to revision_20261203
        if not p.exists() or sha256(p) != r[sha_col]:
            bad.append(str(p))
    return {"csv": str(PROTECTED_CSV), "items": len(rows), "failures": len(bad), "examples": bad[:10],
            "columns_used": [path_col, sha_col]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    t0 = time.time()
    res = {"schema": "shb-offline-protected-integrity/1", "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "protected": check_protected(), "manifests": {k: check_manifest(v) for k, v in MANIFESTS.items()}}
    res["status"] = "PASS" if res["protected"]["failures"] == 0 and all(
        m["missing"] == 0 and m["mismatch"] == 0 for m in res["manifests"].values()) else "FAIL"
    res["seconds"] = round(time.time() - t0, 1)
    out = Path(a.out)
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(res["status"], {k: (v["missing"], v["mismatch"]) for k, v in res["manifests"].items()}, res["protected"]["failures"])
    return 0 if res["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
