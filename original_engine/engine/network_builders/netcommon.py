"""Shared helpers for sidecar network builders (NETWORK_ARTIFACT_CONTRACT_V1).

Writes only under S/networks. Never imports anything from Downloads; never
touches state/, cells/, accepted/ or attempts/.
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

REV = Path(r"C:\NTUST_PAPER\outputs\00_CURRENT\STRUCTURAL_HOLE_MEASUREMENT_BENCHMARK_20261202\revision_20261203")
OFFLINE = REV / "implementation_inventory_20261204" / "offline_engineering_20261207"
S = OFFLINE / "offline_supervisor_20261208"
NETWORKS = S / "networks"
BUILDERS = NETWORKS / "builders"
BUILDER_ID = "inv_cit_asg"
MANIFEST_SHARD = NETWORKS / f"NETWORK_MANIFEST_{BUILDER_ID}.csv"

COHORT_FP_CSV = OFFLINE / "production_cohort_window_fingerprints_20261207" / "COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv"
COHORT_IDS_GZ = OFFLINE / "production_cohort_correction_20261207_v3" / "CANONICAL_UTILITY_PATENT_ID_MANIFEST_CORRECTED_2016_2025.csv.gz"
VALIDATED_INPUT_MANIFEST = S / "registry" / "VALIDATED_NETWORK_INPUT_MANIFEST.csv"

MEASUREMENT_CONTRACT = REV / "01_FINAL_MEASUREMENT_CONTRACT.md"
NETWORK_PROTOCOL = REV / "NETWORK_CONSTRUCTION_PROTOCOL.md"
FROZEN_V2_JSON = OFFLINE / "production_execution_recalculation_20261207_v3" / "FROZEN_QUALITY_AND_NETWORK_CONTRACTS_V2.json"
ARTIFACT_CONTRACT = S / "docs" / "NETWORK_ARTIFACT_CONTRACT_V1.md"

DISK_RESERVE_BYTES = 12 * 1024 ** 3
RSS_CAP_BYTES = 6 * 1024 ** 3
MANIFEST_COLUMNS = [
    "network_layer", "window_id", "graph_type", "status", "receipt_path", "receipt_sha256",
    "network_fingerprint_sha256", "cohort_sorted_patent_id_sha256", "node_count", "edge_count",
    "isolate_count", "max_degree", "built_utc", "builder_id",
]
LEGACY_WINDOW_LABELS = {"2016": "year_2016"}


def window_ids() -> list[tuple[str, list[int]]]:
    out = [(f"year_{y}", [y]) for y in range(2016, 2026)]
    for width in (3, 5):
        for start in range(2016, 2026 - width + 1):
            out.append((f"rolling{width}_{start}_{start + width - 1}", list(range(start, start + width))))
    out.append(("pooled_2016_2025", list(range(2016, 2026))))
    return out


WINDOWS = dict(window_ids())


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def digest_sorted_ids(ids) -> tuple[int, str]:
    """Same digest as production_cohort_window_fingerprints build_window_fingerprints.digest_sorted."""
    h = hashlib.sha256()
    n = 0
    for pid in ids:
        b = pid.encode("ascii")
        h.update(len(b).to_bytes(8, "big"))
        h.update(b)
        n += 1
    return n, h.hexdigest()


def tsv_cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    return str(value)


def canonical_rows_sha256(columns: list[list]) -> str:
    """sha256 of rows as UTF-8 TSV (no header, '\\n' line ends, contract column order, floats repr)."""
    h = hashlib.sha256()
    n = len(columns[0]) if columns else 0
    buf: list[str] = []
    for i in range(n):
        buf.append("\t".join(tsv_cell(col[i]) for col in columns))
        if len(buf) >= 200_000:
            h.update(("\n".join(buf) + "\n").encode("utf-8"))
            buf = []
    if buf:
        h.update(("\n".join(buf) + "\n").encode("utf-8"))
    return h.hexdigest()


def canonical_table_sha256(table, column_order: list[str]) -> str:
    """Canonical content hash for a pyarrow Table, streamed in record batches."""
    h = hashlib.sha256()
    for batch in table.select(column_order).to_batches(max_chunksize=500_000):
        cols = [batch.column(i).to_pylist() for i in range(batch.num_columns)]
        n = batch.num_rows
        if n == 0:
            continue
        lines = ["\t".join(tsv_cell(c[i]) for c in cols) for i in range(n)]
        h.update(("\n".join(lines) + "\n").encode("utf-8"))
    return h.hexdigest()


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def free_disk_bytes(path: Path = NETWORKS) -> int:
    probe = path if path.exists() else S
    return shutil.disk_usage(str(probe)).free


def disk_preflight(estimate_bytes: int) -> tuple[bool, int]:
    free = free_disk_bytes()
    return (free - estimate_bytes) >= DISK_RESERVE_BYTES, free


def peak_rss_bytes() -> int:
    import psutil
    mi = psutil.Process().memory_info()
    return int(getattr(mi, "peak_wset", 0) or getattr(mi, "rss", 0))


def environment() -> dict:
    env = {"python": sys.version.split()[0]}
    for mod in ("pyarrow", "numpy", "psutil"):
        try:
            env[mod] = __import__(mod).__version__
        except Exception as exc:  # recorded, not swallowed silently
            env[mod] = f"UNAVAILABLE:{type(exc).__name__}"
    return env


def load_cohort_fingerprints() -> dict[str, dict]:
    with COHORT_FP_CSV.open("r", encoding="utf-8-sig", newline="") as f:
        return {r["window_id"]: r for r in csv.DictReader(f) if r["cohort_id"] == "ALL_UTILITY"}


def load_cohort_ids_by_year() -> dict[int, list[str]]:
    by_year: dict[int, list[str]] = {y: [] for y in range(2016, 2026)}
    with gzip.open(COHORT_IDS_GZ, "rt", encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        if header != ["patent_id", "grant_year"]:
            raise RuntimeError(f"unexpected cohort manifest header {header}")
        for pid, year in reader:
            by_year[int(year)].append(pid)
    return by_year


def window_cohort(by_year: dict[int, list[str]], years: list[int]) -> list[str]:
    ids: list[str] = []
    for y in years:
        ids.extend(by_year[y])
    ids.sort()
    return ids


def verify_window_cohort(window_id: str, ids_sorted: list[str], fps: dict[str, dict]) -> dict:
    row = fps[window_id]
    n, digest = digest_sorted_ids(ids_sorted)
    ok = n == int(row["patent_count"]) and digest == row["sorted_patent_id_sha256"]
    return {"cohort_id": "ALL_UTILITY", "fingerprint_csv": str(COHORT_FP_CSV),
            "sorted_patent_id_sha256": row["sorted_patent_id_sha256"], "patent_count": int(row["patent_count"]),
            "recomputed_patent_count": n, "recomputed_sorted_patent_id_sha256": digest, "match": ok}


def source_doc(path: Path, section: str) -> dict:
    return {"path": str(path), "sha256": sha256_file(path), "section": section}


def read_manifest_shard() -> list[dict]:
    if not MANIFEST_SHARD.exists():
        return []
    with MANIFEST_SHARD.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def append_manifest_row(row: dict) -> None:
    NETWORKS.mkdir(parents=True, exist_ok=True)
    new = not MANIFEST_SHARD.exists()
    full = {k: ("" if row.get(k) is None else row.get(k)) for k in MANIFEST_COLUMNS}
    with MANIFEST_SHARD.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(full)
        f.flush()
        os.fsync(f.fileno())


def append_blocked_once(layer: str, window_id: str, graph_type: str, status: str, cohort_sha: str = "") -> bool:
    for r in read_manifest_shard():
        if r["network_layer"] == layer and r["window_id"] == window_id and r["status"] == status:
            return False
    append_manifest_row({"network_layer": layer, "window_id": window_id, "graph_type": graph_type,
                         "status": status, "cohort_sorted_patent_id_sha256": cohort_sha,
                         "built_utc": utc_now(), "builder_id": BUILDER_ID})
    return True


def verify_receipt(receipt_path: Path) -> tuple[bool, str]:
    """A receipt verifies if it is PASS and every listed output still has its recorded sha256."""
    if not receipt_path.exists():
        return False, "NO_RECEIPT"
    try:
        rec = json.loads(receipt_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, f"RECEIPT_UNREADABLE:{type(exc).__name__}"
    if rec.get("status") != "NETWORK_PASS_BUILT_SIDECAR":
        return False, f"RECEIPT_STATUS:{rec.get('status')}"
    for out in rec.get("outputs", []):
        p = Path(out["path"])
        if not p.exists():
            return False, f"OUTPUT_MISSING:{p.name}"
        if p.stat().st_size != out["bytes"] or sha256_file(p) != out["sha256"]:
            return False, f"OUTPUT_SHA_MISMATCH:{p.name}"
    return True, "VERIFIED"


def network_fingerprint(layer: str, window_id: str, graph_type: str, semantic_contract: dict,
                        cohort_sha: str, output_hashes: dict[str, str]) -> str:
    payload = {"network_layer": layer, "window_id": window_id, "graph_type": graph_type,
               "semantic_contract_sha256": sha256_text(canonical_json(semantic_contract)),
               "cohort_sorted_patent_id_sha256": cohort_sha,
               "canonical_content_sha256": dict(sorted(output_hashes.items()))}
    return sha256_text(canonical_json(payload))
