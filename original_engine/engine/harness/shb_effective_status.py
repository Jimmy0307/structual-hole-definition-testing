"""M2 explicit state-precedence guard (RESEARCHER_DECISIONS_P4.md round 9, M2).

The supervisor must never admit a queue row whose effective research status is not BLOCKED. The effective status comes
from two pinned, immutable V3.3 artefacts built by p4_staging_m2/scripts/m2_reconcile.py:

  ADJUDICATION_SIDECAR_V3_3_R2.csv  verified R4-Q2 rows (NOT_APPLICABLE_DOMAIN, EQUIVALENCE_SIDECAR)
  EFFECTIVE_QUEUE_VIEW_V3_3_R2.csv  one row per queue_id with the precedence already applied

Precedence (highest first):
  ACCEPTED_PRODUCTION_RESULT > REUSE_ACCEPTED > ACCEPTED_VIA_EXTENSION > NOT_APPLICABLE
  > NOT_APPLICABLE_DOMAIN > EQUIVALENCE_SIDECAR > BLOCKED
Only BLOCKED is admissible.

Fail closed:
  * no ``m2_effective_status`` config, no pin, a missing file or a sha256 that differs from its pin raises GateFail
    (M2_EFFECTIVE_STATUS_*) on every call, so nothing is admitted and the run stops with that code;
  * a view that disagrees with the sidecar, or is bound to a different queue sha, raises GateFail;
  * an unknown queue_id, a scope mismatch, a non-BLOCKED effective status, a sidecar row, or a raw row status that is
    already final (N/A, reuse, accepted, p1 accepted path) is refused with a row-level code.
"""
from __future__ import annotations

import csv
import json
import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from shb_io import GateFail

CFG_KEY = "m2_effective_status"
ACC, REUSE, VIA_EXT = "ACCEPTED_PRODUCTION_RESULT", "REUSE_ACCEPTED", "ACCEPTED_VIA_EXTENSION"
NA, NAD, EQS, BLK = "NOT_APPLICABLE", "NOT_APPLICABLE_DOMAIN", "EQUIVALENCE_SIDECAR", "BLOCKED"
PRECEDENCE: tuple[str, ...] = (ACC, REUSE, VIA_EXT, NA, NAD, EQS, BLK)
ADMISSIBLE = BLK
FINAL_RAW_STATUSES = frozenset({NA, REUSE, ACC})
PASS = "PASS"


def resolve_precedence(candidates: list[str] | tuple[str, ...] | set[str]) -> str:
    """Highest-precedence status among ``candidates`` (BLOCKED when empty); unknown statuses fail closed."""
    unknown = [c for c in candidates if c not in PRECEDENCE]
    if unknown:
        raise GateFail("M2_EFFECTIVE_STATUS_UNKNOWN_STATUS", ",".join(sorted(unknown)))
    return min(list(candidates) + [BLK], key=PRECEDENCE.index)


@dataclass(frozen=True)
class EffectiveStatus:
    view: Mapping[str, Mapping[str, str]]
    sidecar: Mapping[str, str]
    view_sha256: str
    sidecar_sha256: str


_CACHE: dict[tuple, EffectiveStatus] = {}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _settings(cfg: Mapping[str, Any]) -> dict[str, str]:
    settings = cfg.get(CFG_KEY)
    if not isinstance(settings, Mapping):
        raise GateFail("M2_EFFECTIVE_STATUS_NOT_CONFIGURED", f"config key {CFG_KEY!r} missing")
    for key in ("view_path", "view_sha256", "sidecar_path", "sidecar_sha256", "queue_sha256"):
        if not settings.get(key):
            raise GateFail("M2_EFFECTIVE_STATUS_NOT_PINNED", key)
    return {k: str(v) for k, v in settings.items()}


def _stat_key(path: Path) -> tuple[int, int]:
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def _read(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def load(cfg: Mapping[str, Any]) -> EffectiveStatus:
    """Pinned view + sidecar. Re-hashed whenever path, pin, size or mtime changes; any defect raises GateFail."""
    s = _settings(cfg)
    if cfg.get("queue_sha256") and cfg["queue_sha256"].lower() != s["queue_sha256"].lower():
        raise GateFail("M2_EFFECTIVE_STATUS_QUEUE_SHA_MISMATCH", f"queue {cfg['queue_sha256']} != view-bound {s['queue_sha256']}")
    view_path, side_path = Path(s["view_path"]), Path(s["sidecar_path"])
    for code, path in (("M2_EFFECTIVE_STATUS_VIEW_MISSING", view_path), ("M2_EFFECTIVE_STATUS_SIDECAR_MISSING", side_path)):
        if not path.is_file():
            raise GateFail(code, str(path))
    key = (str(view_path), s["view_sha256"].lower(), _stat_key(view_path), str(side_path), s["sidecar_sha256"].lower(), _stat_key(side_path))
    cached = _CACHE.get(key)
    if cached is not None:
        return cached
    side_sha = _sha256(side_path)
    if side_sha != s["sidecar_sha256"].lower():
        raise GateFail("M2_EFFECTIVE_STATUS_SIDECAR_SHA_MISMATCH", f"{side_sha} != pinned {s['sidecar_sha256']}")
    view_sha = _sha256(view_path)
    if view_sha != s["view_sha256"].lower():
        raise GateFail("M2_EFFECTIVE_STATUS_VIEW_SHA_MISMATCH", f"{view_sha} != pinned {s['view_sha256']}")
    view: dict[str, dict[str, str]] = {}
    for row in _read(view_path):
        qid = row.get("queue_id", "")
        if not qid or qid in view or row.get("effective_research_status") not in PRECEDENCE:
            raise GateFail("M2_EFFECTIVE_STATUS_VIEW_MALFORMED", qid or "<empty queue_id>")
        view[qid] = row
    sidecar: dict[str, str] = {}
    for row in _read(side_path):
        qid, status = row.get("queue_id", ""), row.get("effective_status", "")
        if not qid or qid in sidecar or status not in (NAD, EQS):
            raise GateFail("M2_EFFECTIVE_STATUS_SIDECAR_MALFORMED", qid or "<empty queue_id>")
        sidecar[qid] = status
        eff = view.get(qid, {}).get("effective_research_status")
        if eff is None or PRECEDENCE.index(eff) > PRECEDENCE.index(status):
            # the view must carry the sidecar status or something of higher precedence
            raise GateFail("M2_EFFECTIVE_STATUS_VIEW_SIDECAR_INCONSISTENT", f"{qid}: view={eff} sidecar={status}")
    loaded = EffectiveStatus(view=view, sidecar=sidecar, view_sha256=view_sha, sidecar_sha256=side_sha)
    _CACHE.clear()
    _CACHE[key] = loaded
    return loaded


def row_verdict(cfg: Mapping[str, Any], row: Mapping[str, str], allow_accepted: bool = False) -> tuple[bool, str]:
    """(admissible, code). Raises GateFail only for artefact/config defects (which block every row).

    ``allow_accepted`` is for re-verifying an existing acceptance (queue snapshot): an effective
    ACCEPTED_PRODUCTION_RESULT row then passes; every other non-BLOCKED status is still refused."""
    state = load(cfg)
    qid = row.get("queue_id", "")
    entry = state.view.get(qid)
    if entry is None:
        return False, "M2_EFFECTIVE_STATUS_ROW_UNKNOWN"
    if any(entry.get(k, "") != row.get(k, "") for k in ("method_id", "network_layer", "window")):
        return False, "M2_EFFECTIVE_STATUS_ROW_SCOPE_MISMATCH"
    if qid in state.sidecar:
        return False, f"M2_EFFECTIVE_STATUS_{state.sidecar[qid]}"
    effective = entry["effective_research_status"]
    if allow_accepted and effective == ACC:
        return True, "PASS_EXISTING_ACCEPTANCE"
    if effective != ADMISSIBLE:
        return False, f"M2_EFFECTIVE_STATUS_{effective}"
    for field in ("status", "status_after_p1", "status_after_offline"):
        if row.get(field, "") in FINAL_RAW_STATUSES:
            return False, f"M2_RAW_STATUS_FINAL:{field}={row[field]}"
    if row.get("p1_accepted_result_path") or row.get("offline_accepted_result_path"):
        return False, "M2_RAW_ROW_HAS_ACCEPTED_RESULT_PATH"
    return True, PASS


def is_admissible(cfg: Mapping[str, Any], row: Mapping[str, str]) -> bool:
    return row_verdict(cfg, row)[0]


def assert_admissible(cfg: Mapping[str, Any], row: Mapping[str, str], allow_accepted: bool = False) -> None:
    ok, code = row_verdict(cfg, row, allow_accepted)
    if not ok:
        raise GateFail(code, row.get("queue_id", ""))


def settled_cells(cfg: Mapping[str, Any]) -> frozenset[tuple[str, str, str]]:
    """(method_id, network_layer, window) of every view row whose effective status is not BLOCKED, with the configured
    window labels also mapped (``window_label_map``, e.g. "2016" -> "year_2016").

    For pilot-only cells (a pilot window that has no admitted queue row, so lane_of / verify_lane_row never see it):
    a caller choosing such a window must skip these cells, exactly as it skips raw settled queue cells. Raises
    GateFail like ``load`` when the pinned artefacts are absent or changed."""
    state = load(cfg)
    label_map = dict(cfg.get("window_label_map") or {})
    out: set[tuple[str, str, str]] = set()
    for row in state.view.values():
        if row.get("effective_research_status") == ADMISSIBLE:
            continue
        window = row.get("window", "")
        for w in {window, label_map.get(window, window)}:
            out.add((row.get("method_id", ""), row.get("network_layer", ""), w))
    return frozenset(out)


# ------------------------------------------------------------------------------------------------ round 10 item 5
# Prepare, dispatch, exec and accept must use the same adjudication version. Prepare records the pinned binding in
# every manifest (shb_bindings window/sidecar context -> manifest core ``network_binding[MANIFEST_KEY]``, covered by the
# manifest's binding_sha256; not a pilot-contract key for C1, so a re-pin re-prepares but never forces a pilot); exec
# and accept re-verify it
# (shb_bindings.verify_method_gate); the planner and the dispatcher can ask binding_status / dispatch_block_code
# before releasing a job. Every stage reads the pins from the same place: shb_config.load_config(--config | env
# SHB_OFFLINE_CONFIG | DEFAULTS); the supervisor passes its own --config to every child.
MANIFEST_KEY = "m2_effective_status_binding"
BINDING_SCHEMA = "shb-m2-effective-status-binding/1"
BINDING_FIELDS = ("schema", "view_sha256", "sidecar_sha256", "queue_sha256")
CODE_BINDING_MISSING = "M2_EFFECTIVE_STATUS_BINDING_MISSING"
CODE_VIEW_CHANGED = "M2_EFFECTIVE_STATUS_VIEW_CHANGED_SINCE_PREPARE"
CODE_MANIFEST_UNREADABLE = "M2_EFFECTIVE_STATUS_MANIFEST_UNREADABLE"
MANIFEST_JOB_KINDS = frozenset({"pilot_run_1", "pilot_run_2", "run", "accept"})


def manifest_binding(cfg: Mapping[str, Any]) -> dict[str, Any]:
    """The binding a cell is prepared under (location-independent: shas, not paths). Raises GateFail like ``load``."""
    state = load(cfg)
    s = _settings(cfg)
    return {"schema": BINDING_SCHEMA, "view_sha256": state.view_sha256, "sidecar_sha256": state.sidecar_sha256,
            "queue_sha256": s["queue_sha256"].lower(), "view_rows": len(state.view), "sidecar_rows": len(state.sidecar)}


def recorded_binding(manifest: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The binding recorded at prepare (``network_binding[MANIFEST_KEY]``), None when absent (pre-M2 manifest)."""
    network_binding = manifest.get("network_binding")
    recorded = network_binding.get(MANIFEST_KEY) if isinstance(network_binding, Mapping) else None
    return recorded if isinstance(recorded, Mapping) else None


def binding_status(cfg: Mapping[str, Any], manifest: Mapping[str, Any]) -> tuple[bool, str]:
    """(True, PASS) when the manifest was prepared under the binding pinned now; else (False, code).
    Artefact or config defects raise GateFail (fail closed)."""
    recorded = recorded_binding(manifest)
    if recorded is None:
        return False, CODE_BINDING_MISSING
    current = manifest_binding(cfg)
    if any(str(recorded.get(k, "")).lower() != str(current[k]).lower() for k in BINDING_FIELDS):
        return False, CODE_VIEW_CHANGED
    return True, PASS


def verify_manifest_binding(cfg: Mapping[str, Any], manifest: Mapping[str, Any]) -> None:
    ok, code = binding_status(cfg, manifest)
    if not ok:
        recorded = recorded_binding(manifest) or {}
        raise GateFail(code, f"{manifest.get('cell_group') or manifest.get('method_id')}/{manifest.get('window_id')}: "
                             f"prepared view={recorded.get('view_sha256')} sidecar={recorded.get('sidecar_sha256')}; "
                             f"re-prepare required")


def dispatch_block_code(cfg: Mapping[str, Any], job: Mapping[str, Any]) -> str | None:
    """Planner / dispatcher check for a manifest job (run / pilot run / accept): None when it may be released, else
    the block code. Prepare and other job kinds are not manifest-bound (None)."""
    if job.get("kind") not in MANIFEST_JOB_KINDS:
        return None
    try:
        manifest = json.loads(Path(str(job["manifest_path"])).read_text(encoding="utf-8"))
        ok, code = binding_status(cfg, manifest)
    except GateFail as exc:
        return exc.code
    except (OSError, ValueError, KeyError, TypeError):
        return CODE_MANIFEST_UNREADABLE
    return None if ok else code
