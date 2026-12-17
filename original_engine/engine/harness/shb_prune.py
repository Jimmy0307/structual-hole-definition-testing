"""Disk hygiene for attempt directories (never touches accepted records, receipts, logs or anything outside root).

* After a cell is accepted: delete the chunk checkpoints (``checkpoints\\``) of every run of that cell. The final
  outputs (``results\\RESULT_ROWS.jsonl.gz``, ``results\\RESULT.parquet``), ``ORACLE_REPORT.json``, execution and
  failure receipts, resume-state markers and process markers are kept.
* For unaccepted cells: keep the checkpoints of the runs of the 2 newest manifest versions (they may resume);
  delete the checkpoints of older versions. Runs holding a RUN_LOCK.json (possibly live) are skipped.
"""
from __future__ import annotations

import os
import re
import shutil
import stat
from pathlib import Path
from typing import Any

from shb_config import ensure_under_root, root
from shb_io import utc_now, write_once_json

_VERSION_IN_RUN = re.compile(r"-v(\d{3,})$")


def _dir_bytes(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _prune_run(cfg: dict[str, Any], run_dir: Path, reason: str) -> int:
    checkpoints = run_dir / "checkpoints"
    if not checkpoints.is_dir() or (run_dir / "RUN_LOCK.json").exists():
        return 0
    target = ensure_under_root(cfg, checkpoints)
    if "attempts" not in target.parts:
        return 0
    removed = _dir_bytes(target)
    try:
        shutil.rmtree(target, onexc=_clear_readonly_and_retry)
    except OSError as exc:
        # Disk hygiene is best-effort: a checkpoint dir that cannot be deleted (e.g. Windows read-only attribute
        # left by an older run) must never fail an acceptance. Record it visibly instead.
        marker = run_dir / f"CHECKPOINT_PRUNE_FAILED_{utc_now().replace(':', '').replace('-', '')[:15]}.json"
        if not marker.exists():
            write_once_json(ensure_under_root(cfg, marker), {"schema": "shb-offline-checkpoint-prune-failed/1",
                                                              "reason": reason, "error": f"{type(exc).__name__}: {exc}",
                                                              "failed_utc": utc_now()})
        return 0
    marker = run_dir / "CHECKPOINTS_PRUNED.json"
    if not marker.exists():
        write_once_json(ensure_under_root(cfg, marker), {"schema": "shb-offline-checkpoint-prune/1", "reason": reason,
                                                          "removed_bytes": removed, "pruned_utc": utc_now()})
    return removed


def _clear_readonly_and_retry(func: Any, path: str, exc: BaseException) -> None:
    """shutil.rmtree onexc hook: Windows refuses to delete read-only files/dirs; clear the attribute once and retry."""
    if not isinstance(exc, PermissionError):
        raise exc
    os.chmod(path, stat.S_IWRITE | stat.S_IREAD | stat.S_IEXEC)
    func(path)


def _cell_runs(cfg: dict[str, Any], method_id: str, window_id: str) -> list[Path]:
    base = root(cfg) / "attempts" / method_id / window_id
    return sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []


def prune_accepted_cell(cfg: dict[str, Any], method_id: str, window_id: str) -> int:
    return sum(_prune_run(cfg, run, "CELL_ACCEPTED") for run in _cell_runs(cfg, method_id, window_id))


def prune_old_versions(cfg: dict[str, Any], method_id: str, window_id: str, keep_versions: int = 2) -> int:
    runs = _cell_runs(cfg, method_id, window_id)
    versions = sorted({int(m.group(1)) for r in runs if (m := _VERSION_IN_RUN.search(r.name))})
    keep = set(versions[-keep_versions:])
    removed = 0
    for run in runs:
        match = _VERSION_IN_RUN.search(run.name)
        if match and int(match.group(1)) not in keep:
            removed += _prune_run(cfg, run, "SUPERSEDED_OLDER_THAN_LAST_2_VERSIONS")
    return removed
