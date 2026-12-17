"""TEST-ONLY M2 fixture support: a synthetic effective-status view + adjudication sidecar for a synthetic queue.

The staged M2 guard (harness/shb_effective_status.py) fails closed unless the config carries ``m2_effective_status``
with a view and a sidecar pinned by sha256 and bound to the queue sha256. Synthetic test queues are unknown to the
production V3.3 R2 view, so every synthetic config needs its own pinned pair. ``attach(cfg)`` builds that pair from
``cfg["queue_path"]`` and returns a NEW config dict (the input is not mutated) carrying the pins.

Synthetic effective status = the raw queue status mapped through the M2 precedence (no sidecar rows unless a test
passes them explicitly), so the guard is transparent for every synthetic BLOCKED row and refuses raw final rows,
which is what the pre-M2 harness already did for those rows.

Files are content-addressed (``M2_FIXTURE_VIEW_<queue sha[:16]>.csv`` next to the queue), so re-attaching after a queue
rewrite never overwrites the pair an earlier config still pins.
"""
from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path
from typing import Any, Iterable, Mapping

CFG_KEY = "m2_effective_status"
ACC, REUSE, VIA_EXT = "ACCEPTED_PRODUCTION_RESULT", "REUSE_ACCEPTED", "ACCEPTED_VIA_EXTENSION"
NA, NAD, EQS, BLK = "NOT_APPLICABLE", "NOT_APPLICABLE_DOMAIN", "EQUIVALENCE_SIDECAR", "BLOCKED"
PRECEDENCE = (ACC, REUSE, VIA_EXT, NA, NAD, EQS, BLK)
RAW_FIELDS = ("status_after_offline", "status_after_p1", "status")
VIEW_FIELDS = ["queue_id", "queue_part", "method_id", "network_layer", "window", "raw_status", "effective_research_status",
               "precedence_rule", "matched_candidates", "sidecar_reason_code", "kept_blocked_reason"]
SIDE_FIELDS = ["queue_id", "method_id", "network_layer", "window", "effective_status", "reason_code"]


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv_bytes(fields: list[str], rows: Iterable[Mapping[str, str]]) -> bytes:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def raw_status(row: Mapping[str, str]) -> str:
    """First non-empty raw status (offline > p1 > frozen), BLOCKED when none is set."""
    for field in RAW_FIELDS:
        value = row.get(field) or ""
        if value:
            return value
    return BLK


def _effective(raw: str, sidecar_status: str | None) -> tuple[str, list[str]]:
    candidates = [s for s in (ACC, REUSE, NA) if s == raw]
    if sidecar_status:
        candidates.append(sidecar_status)
    candidates.append(BLK)
    return min(candidates, key=PRECEDENCE.index), candidates


def _write_pair(queue: list[Mapping[str, str]], directory: Path, queue_sha: str,
                sidecar_rows: Mapping[str, Mapping[str, str]] | None) -> dict[str, str]:
    side_in = dict(sidecar_rows or {})
    side_rows, view_rows, seen = [], [], set()
    for row in queue:
        qid = row.get("queue_id", "")
        if not qid or qid in seen:  # the guard refuses duplicate ids; the harness reports them (LANE_QUEUE_ROW_NOT_UNIQUE)
            continue
        seen.add(qid)
        extra = side_in.get(qid)
        side_status = extra.get("effective_status") if extra else None
        if side_status not in (None, NAD, EQS):
            raise ValueError(f"fixture sidecar status must be {NAD} or {EQS}: {qid}={side_status}")
        raw = raw_status(row)
        eff, candidates = _effective(raw, side_status)
        key = {k: row.get(k, "") for k in ("method_id", "network_layer", "window")}
        if side_status:
            side_rows.append({"queue_id": qid, **key, "effective_status": side_status, "reason_code": extra.get("reason_code", "TEST")})
        view_rows.append({"queue_id": qid, "queue_part": "BASE", **key, "raw_status": raw, "effective_research_status": eff,
                          "precedence_rule": "FIXTURE", "matched_candidates": ">".join(candidates),
                          "sidecar_reason_code": extra.get("reason_code", "") if extra else "", "kept_blocked_reason": ""})
    view_bytes, side_bytes = _csv_bytes(VIEW_FIELDS, view_rows), _csv_bytes(SIDE_FIELDS, side_rows)
    tag = _sha_bytes(queue_sha.encode() + view_bytes + side_bytes)[:16]
    view_path = directory / f"M2_FIXTURE_VIEW_{tag}.csv"
    side_path = directory / f"M2_FIXTURE_SIDECAR_{tag}.csv"
    for path, payload in ((view_path, view_bytes), (side_path, side_bytes)):
        if not path.is_file() or path.read_bytes() != payload:
            path.write_bytes(payload)
    return {"view_path": str(view_path), "view_sha256": _sha_bytes(view_bytes), "sidecar_path": str(side_path),
            "sidecar_sha256": _sha_bytes(side_bytes), "queue_sha256": queue_sha}


def build_pair(queue_path: Path, sidecar_rows: Mapping[str, Mapping[str, str]] | None = None) -> dict[str, str]:
    """Write the content-addressed view + sidecar for ``queue_path``; returns the ``m2_effective_status`` settings."""
    queue_path = Path(queue_path)
    queue_sha = _sha_bytes(queue_path.read_bytes())
    with queue_path.open("r", encoding="utf-8-sig", newline="") as stream:
        queue = list(csv.DictReader(stream))
    return _write_pair(queue, queue_path.parent, queue_sha, sidecar_rows)


def attach_rows(cfg: Mapping[str, Any], rows: Iterable[Mapping[str, str]], directory: Path,
                sidecar_rows: Mapping[str, Mapping[str, str]] | None = None) -> dict[str, Any]:
    """For unit tests that hand-build queue rows (no queue file): a copy of ``cfg`` pinned to a view of ``rows``,
    bound to the config's own ``queue_sha256``."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    return {**cfg, CFG_KEY: _write_pair(list(rows), directory, str(cfg.get("queue_sha256", "")).lower(), sidecar_rows)}


def attach(cfg: Mapping[str, Any], sidecar_rows: Mapping[str, Mapping[str, str]] | None = None) -> dict[str, Any]:
    """Return a copy of ``cfg`` whose ``m2_effective_status`` pins a fixture pair for ``cfg["queue_path"]``.

    ``cfg["queue_sha256"]`` is left as the caller set it: when it does not match the queue file, the guard still
    blocks (exactly as the harness's own queue pin does), so queue-tamper tests keep their meaning."""
    settings = build_pair(Path(cfg["queue_path"]), sidecar_rows)
    return {**cfg, CFG_KEY: settings}
