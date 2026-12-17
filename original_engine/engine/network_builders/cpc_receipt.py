"""NETWORK_RECEIPT.json construction/verification and the append-only manifest shard."""
from __future__ import annotations

import csv
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from cpc_inputs import S, sha256_file

NET = S / "networks"
BUILDER_ID = "cpc"
MANIFEST = NET / f"NETWORK_MANIFEST_{BUILDER_ID}.csv"
RECEIPT_SCHEMA = "shb-sidecar-network-receipt/1"
PASS = "NETWORK_PASS_BUILT_SIDECAR"
MANIFEST_COLUMNS = ["network_layer", "window_id", "graph_type", "status", "receipt_path", "receipt_sha256",
                    "network_fingerprint_sha256", "cohort_sorted_patent_id_sha256", "node_count", "edge_count",
                    "isolate_count", "max_degree", "built_utc", "builder_id"]
BUILDER_FILES = ("build_cpc_layers.py", "cpc_core.py", "cpc_graph.py", "cpc_inputs.py", "cpc_parity.py", "cpc_receipt.py")


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def code_records(builders_dir: Path | None = None) -> list[dict]:
    d = builders_dir or Path(__file__).resolve().parent
    return [{"path": str(d / name), "sha256": sha256_file(d / name)} for name in BUILDER_FILES]


def network_fingerprint(layer: str, window: str, graph_type: str, semantic_contract: dict,
                        cohort_sha: str, outputs: list[dict]) -> tuple[str, str]:
    sem_sha = sha256_text(canonical_json(semantic_contract))
    payload = {"network_layer": layer, "window_id": window, "graph_type": graph_type,
               "semantic_contract_sha256": sem_sha, "cohort_sorted_patent_id_sha256": cohort_sha,
               "canonical_content_sha256": {Path(o["path"]).name: o["canonical_content_sha256"] for o in outputs}}
    return sha256_text(canonical_json(payload)), sem_sha


def write_json_atomic(path: Path, obj) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def verify_receipt(window_dir: Path, layer: str, window: str, current_code: list[dict] | None = None) -> tuple[bool, str, dict | None]:
    path = window_dir / "NETWORK_RECEIPT.json"
    if not path.exists():
        return False, "NO_RECEIPT", None
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return False, f"RECEIPT_UNREADABLE:{type(exc).__name__}", None
    if rec.get("schema") != RECEIPT_SCHEMA or rec.get("status") != PASS:
        return False, "RECEIPT_NOT_PASS", rec
    if rec.get("network_layer") != layer or rec.get("window_id") != window:
        return False, "RECEIPT_IDENTITY_MISMATCH", rec
    for o in rec.get("outputs", []):
        p = Path(o["path"])
        if not p.exists() or p.stat().st_size != o["bytes"] or sha256_file(p) != o["sha256"]:
            return False, f"OUTPUT_HASH_MISMATCH:{p.name}", rec
    fp, _ = network_fingerprint(layer, window, rec["graph_type"], rec["semantic_contract"],
                                rec["cohort"]["sorted_patent_id_sha256"], rec["outputs"])
    if fp != rec.get("network_fingerprint_sha256"):
        return False, "NETWORK_FINGERPRINT_MISMATCH", rec
    if current_code is not None and rec["builder"]["code"] != current_code:
        return False, "BUILDER_CODE_CHANGED", rec
    return True, "VERIFIED", rec


def manifest_rows() -> list[dict]:
    if not MANIFEST.exists():
        return []
    with MANIFEST.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def append_manifest(row: dict) -> None:
    NET.mkdir(parents=True, exist_ok=True)
    new = not MANIFEST.exists()
    full = {k: ("" if row.get(k) is None else row.get(k)) for k in MANIFEST_COLUMNS}
    full.setdefault("builder_id", BUILDER_ID)
    full["builder_id"] = BUILDER_ID
    full["built_utc"] = full["built_utc"] or utc_now()
    with MANIFEST.open("a", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=MANIFEST_COLUMNS, lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(full)
        f.flush()
        os.fsync(f.fileno())


def pass_row(rec: dict, receipt_path: Path) -> dict:
    c = rec["counts"]
    return {"network_layer": rec["network_layer"], "window_id": rec["window_id"], "graph_type": rec["graph_type"],
            "status": PASS, "receipt_path": str(receipt_path), "receipt_sha256": sha256_file(receipt_path),
            "network_fingerprint_sha256": rec["network_fingerprint_sha256"],
            "cohort_sorted_patent_id_sha256": rec["cohort"]["sorted_patent_id_sha256"],
            "node_count": c["node_count"], "edge_count": c["edge_count"], "isolate_count": c["isolate_count"],
            "max_degree": c["max_degree"], "built_utc": rec.get("built_utc", "")}


def blocked_row(layer: str, window: str, graph_type: str, status: str) -> dict:
    return {"network_layer": layer, "window_id": window, "graph_type": graph_type, "status": status}


def manifest_has_pass(layer: str, window: str, receipt_sha: str) -> bool:
    return any(r["network_layer"] == layer and r["window_id"] == window and r["status"] == PASS
               and r["receipt_sha256"] == receipt_sha for r in manifest_rows())
