"""Generic hash-bound executor for one plugin cell (generalisation of P1 rsh_executor_v3).

Gates (all re-verified at run time): manifest schema + binding hash, input/code hashes, plugin identity,
registry gate, queue lane row, source release, cohort and network bindings, resource preflight and pre-run
receipts, graph contract, attached domain inputs, plugin domain_check. Then checkpointed, resumable, atomic
chunks (P0 cell_runner primitives), the plugin's independent oracle, a parquet result table and an append-only
execution receipt.

Why not ``cell_runner.run_checkpointed_chunks`` itself: it is hard-wired to ``sparse_local_constraint_chunk`` and
rewrites a mutable RESUME_STATE.json via os.replace (the cause of P0's three Windows PermissionError failures).
This executor reuses P0's _atomic_write, _preserve_orphan and _jsonl_bytes for row parts, but writes commits,
resume states and contracts with its own atomic write-once writer (temp + fsync + link): P0's _append_only_json
writes in place, so a crash could leave a truncated commit. Unparseable commits found on resume are quarantined
(renamed *.corrupt-*, listed in the receipt) and the chunk is recomputed.

V3.4 CANDIDATE (R12-RES): a manifest whose core carries ``execution_mode`` (authorised pair-level plugins only, see
shb_streaming / shb_config.streaming_graph_mode) runs the plugin's compute_chunk on a deterministic ego-range plan with
one commit per range and a streaming merge (same canonical content, byte-identical parquet; oracle on a lazy row view).
Every other manifest runs exactly as in V3.3.  The receipt also records process I/O counters.

Usage: python -B cell_exec.py --manifest <CELL_MANIFEST.json> --run-id <id> [--config cfg.json]
Exit:  0 PASS, 2 ORACLE_FAIL, 3 GATE_FAIL, 4 RESOURCE_EXCEEDED, 5 TRANSIENT_IO (safe to retry), 1 UNEXPECTED.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import re
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

from shb_io import (  # noqa: E402
    EXIT_ORACLE_FAIL, EXIT_PASS, EXIT_RESOURCE_EXCEEDED, EXIT_TRANSIENT_IO, GateFail, OracleFail, ResourceExceeded,
    TransientIO, canonical_json, canonical_sha256, classify_exception, emit, install_offline_guard, limit_native_threads, read_json,
    read_recorded_json, require_free_disk, sha256_bytes, sha256_file, utc_now, utc_stamp, verify_records, write_once_json,
)

limit_native_threads()
install_offline_guard()

import psutil  # noqa: E402
import pyarrow as pa  # noqa: E402
import pyarrow.parquet as pq  # noqa: E402

import shb_bindings as bind  # noqa: E402
import shb_cells as cells  # noqa: E402
import shb_plugin as plug  # noqa: E402
import shb_streaming as stream  # noqa: E402  (V3.4 R12-RES: exact streaming graph mode for authorised pair plugins)
from shb_config import ensure_p0_importable, ensure_under_root, load_config, root, safe_component  # noqa: E402

RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
ROWS_NAME = "RESULT_ROWS.jsonl.gz"
ORACLE_NAME = "ORACLE_REPORT.json"
PARQUET_NAME = "RESULT.parquet"
CHUNK_SCHEMA = "shb-offline-chunk-commit/1"
SUSPEND_GAP_SECONDS = 30.0  # watchdog samples every 0.5 s; longer low-CPU gaps are system sleep, not compute


# ---------------------------------------------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------------------------------------------

def verify_gates(cfg: dict[str, Any], manifest_path: Path) -> tuple[dict[str, Any], str, dict[str, Any]]:
    payload = manifest_path.read_bytes()
    manifest_sha = sha256_bytes(payload)
    manifest = cells.load_manifest(manifest_path)
    if any(manifest.get("gates", {}).get(g) != "PASS" for g in cells.REQUIRED_GATES):
        raise GateFail("MANIFEST_GATE_NOT_PASS")
    limits = manifest["resource_limits"]
    caps = cfg["caps"]
    if (
        int(limits["parallel_workers"]) != 1
        or not 0 < int(limits["max_rss_bytes"]) <= int(caps["max_rss_bytes"])
        or not 0 < float(limits["max_wall_seconds"]) <= float(caps["max_wall_seconds"])
        or not 0 < float(limits["max_cpu_seconds"]) <= float(caps["max_cpu_seconds"])
        or int(limits["checkpoint_chunk_nodes"]) <= 0
    ):
        raise GateFail("RESOURCE_LIMITS_OUTSIDE_CAPS")
    cells.effective_limits(cfg, manifest)  # a tier record must match the configured tier exactly (raises GateFail)
    verified_inputs = verify_records(manifest["input_hashes"], "INPUT")
    verified_code = verify_records(manifest["code_hashes"], "CODE")
    if sha256_file(manifest["plugin"]["path"]) != manifest["plugin"]["sha256"]:
        raise GateFail("PLUGIN_SHA256_MISMATCH")

    queue_rows, queue_sha = bind.load_queue(cfg)
    qb = manifest["queue_binding"]
    if qb["source_queue_sha256"] != queue_sha or Path(qb["source_queue_path"]).resolve() != Path(cfg["queue_path"]).resolve():
        raise GateFail("QUEUE_BINDING_SOURCE_MISMATCH")
    lane = bind.lane_by_id(cfg, manifest.get("lane_id"))
    layer = cells.layer_of(manifest)
    lane_match = []
    for r in queue_rows:
        r_lane = bind.lane_of(cfg, r)
        if (r_lane is not None and r_lane["lane_id"] == lane["lane_id"] and r.get("method_id") == manifest["method_id"]
                and r.get("network_layer") == layer and bind.queue_window(cfg, r, r_lane) == manifest["window_id"]):
            lane_match.append(r)
    queue_row = None
    if qb["queue_row_present"]:
        matches = [r for r in queue_rows if r.get(bind.QUEUE_ID_FIELD) == qb["queue_cell_id"]]
        if len(matches) != 1:
            raise GateFail("SOURCE_QUEUE_ROW_NOT_UNIQUE", qb["queue_cell_id"])
        queue_row = matches[0]
        bind.verify_lane_row(cfg, queue_row, manifest["method_id"], manifest["window_id"], lane["lane_id"], layer)
        if canonical_sha256(queue_row) != qb["row_sha256"]:
            raise GateFail("QUEUE_ROW_CONTENT_CHANGED")
    else:
        if manifest["cell_kind"] != cells.KIND_PILOT or lane_match:
            raise GateFail("QUEUE_ROW_ABSENCE_NOT_ALLOWED")

    bind.verify_method_gate(cfg, manifest)

    bind.verify_window_context(cfg, manifest, queue_row)
    preflight = read_recorded_json(manifest["resource_preflight"]["path"], manifest["resource_preflight"]["sha256"], "RESOURCE_PREFLIGHT")
    if (
        preflight.get("status") != "PASS_BOUNDED_RESOURCE_PREFLIGHT"
        or preflight.get("binding_sha256") != manifest["binding_sha256"]
        or preflight.get("network_fingerprint_sha256") != manifest["network_fingerprint_sha256"]
    ):
        raise GateFail("RESOURCE_PREFLIGHT_RECEIPT_FAIL")
    pre_run = read_recorded_json(manifest["pre_run_contract"]["path"], manifest["pre_run_contract"]["sha256"], "PRE_RUN_CONTRACT")
    if (
        pre_run.get("status") != "PASS_PRE_RUN_CONTRACT"
        or pre_run.get("binding_sha256") != manifest["binding_sha256"]
        or any(v != "PASS" for v in pre_run.get("checks", {}).values())
    ):
        raise GateFail("PRE_RUN_CONTRACT_RECEIPT_FAIL")
    verify_records(manifest.get("attached_domain_inputs", []), "ATTACHED_DOMAIN_INPUT")
    evidence = {
        "manifest_sha256": manifest_sha,
        "verified_inputs": verified_inputs,
        "verified_code": verified_code,
        "queue_row_present": qb["queue_row_present"],
        "resource_preflight_sha256": manifest["resource_preflight"]["sha256"],
        "pre_run_contract_sha256": manifest["pre_run_contract"]["sha256"],
    }
    return manifest, manifest_sha, evidence


def load_plugin_for(cfg: dict[str, Any], manifest: dict[str, Any]):
    module = plug.load_plugin(Path(manifest["plugin"]["path"]), Path(cfg["methods_dir"]), manifest["method_id"])
    if (
        module.PLUGIN_VERSION != manifest["plugin"]["plugin_version"]
        or plug.parameter_sha256(module) != manifest["parameter_sha256"]
        or canonical_json(module.DOMAIN) != canonical_json(manifest["domain"])
        or list(module.OUTPUT_COLUMNS) != manifest["output_columns"]
        or plug.unit_level(module) != manifest["unit_level"]
    ):
        raise GateFail("PLUGIN_CONTRACT_CHANGED_SINCE_PREPARE")
    return module


# ---------------------------------------------------------------------------------------------------------------
# Attempt lock and resource guard
# ---------------------------------------------------------------------------------------------------------------

def acquire_attempt_lock(attempt: Path) -> Path:
    lock = attempt / "RUN_LOCK.json"
    me = psutil.Process()
    payload = canonical_json({"pid": me.pid, "create_time": me.create_time(), "acquired_utc": utc_now()}) + b"\n"
    for _ in range(3):
        try:
            fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                holder = json.loads(lock.read_text(encoding="utf-8"))
                alive = psutil.pid_exists(int(holder["pid"])) and abs(psutil.Process(int(holder["pid"])).create_time() - float(holder["create_time"])) < 1e-3
            except (OSError, ValueError, KeyError, psutil.Error):
                alive = False
            if alive:
                raise TransientIO("ATTEMPT_LOCK_HELD_BY_LIVE_PROCESS", str(lock))
            os.replace(lock, lock.with_name(f"RUN_LOCK.stale-{uuid.uuid4().hex}.json"))
            continue
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        return lock
    raise TransientIO("ATTEMPT_LOCK_CONTENDED", str(lock))


class Guard:
    """Wall/CPU/RSS limits, checked between chunks and by a watchdog thread (hard exit 4 on breach)."""

    def __init__(self, limits: dict[str, Any], on_breach: Callable[[str], None]) -> None:
        self.proc = psutil.Process()
        self.wall_limit = float(limits["max_wall_seconds"])
        self.cpu_limit = float(limits["max_cpu_seconds"])
        self.rss_limit = int(limits["max_rss_bytes"])
        self.start = time.perf_counter()
        times = self.proc.cpu_times()
        self.cpu_start = times.user + times.system
        self.peak_rss = self.proc.memory_info().rss
        self.suspended_seconds = 0.0
        self._last_seen = (self.start, self.cpu_start)
        self._lock = threading.Lock()
        self.on_breach = on_breach
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="shb-watchdog", daemon=True)

    def usage(self) -> dict[str, float]:
        times = self.proc.cpu_times()
        memory = self.proc.memory_info()
        rss = memory.rss
        self.peak_rss = max(self.peak_rss, rss, getattr(memory, "peak_wset", rss))
        now, cpu = time.perf_counter(), times.user + times.system
        with self._lock:
            # System sleep / hibernate (lid close): the watchdog samples every 0.5 s, so a long wall gap during which
            # this process used almost no CPU is a suspension, not computation; it is not charged to the wall limit.
            wall_gap, cpu_gap = now - self._last_seen[0], cpu - self._last_seen[1]
            if wall_gap > SUSPEND_GAP_SECONDS and cpu_gap < 0.5 * wall_gap:
                credit = wall_gap - cpu_gap
                self.start += credit
                self.suspended_seconds += credit
            self._last_seen = (now, cpu)
            wall = now - self.start
        return {"wall": wall, "cpu": cpu - self.cpu_start, "rss": rss, "peak_rss": self.peak_rss}

    def breach(self) -> str | None:
        u = self.usage()
        if u["wall"] > self.wall_limit:
            return f"MAX_WALL_SECONDS:{u['wall']:.1f}>{self.wall_limit}"
        if u["cpu"] > self.cpu_limit:
            return f"MAX_CPU_SECONDS:{u['cpu']:.1f}>{self.cpu_limit}"
        if max(u["rss"], u["peak_rss"]) > self.rss_limit:  # peak working set catches spikes between samples
            return f"MAX_RSS_BYTES:{max(u['rss'], u['peak_rss'])}>{self.rss_limit}"
        return None

    def check(self) -> None:
        reason = self.breach()
        if reason:
            raise ResourceExceeded("RESOURCE_LIMIT_EXCEEDED", reason)

    def _watch(self) -> None:
        while not self._stop.wait(0.5):
            reason = self.breach()
            if reason:
                self.on_breach(reason)
                os._exit(EXIT_RESOURCE_EXCEEDED)

    def __enter__(self) -> "Guard":
        self._thread.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self._stop.set()


def pin_single_cpu() -> tuple[list[int] | None, list[int] | None]:
    proc = psutil.Process()
    try:
        before = proc.cpu_affinity()
        slot = int(os.environ.get("SHB_CPU_SLOT", "0"))
        chosen = [before[slot % len(before)]]
        proc.cpu_affinity(chosen)
        return before, proc.cpu_affinity()
    except (AttributeError, psutil.Error, ValueError, IndexError) as exc:
        raise GateFail("CPU_AFFINITY_LIMIT_NOT_ENFORCED", str(exc)) from exc


# ---------------------------------------------------------------------------------------------------------------
# Checkpointed computation (P0 primitives)
# ---------------------------------------------------------------------------------------------------------------

def _validate_rows(rows: Any, columns: list[str], graph: dict[str, Any], start: int | None, stop: int | None) -> list[dict[str, Any]]:
    if not isinstance(rows, list):
        raise GateFail("OUTPUT_ROWS_NOT_LIST")
    wanted = set(columns)
    for row in rows:
        if not isinstance(row, dict) or set(row) != wanted:
            raise GateFail("OUTPUT_SCHEMA_COLUMNS_MISMATCH", repr(sorted(row) if isinstance(row, dict) else type(row)))
    if columns[0] == "node_id" and start is not None:
        expected = list(graph["node_ids"][start:stop])
        if [row["node_id"] for row in rows] != expected:
            raise GateFail("OUTPUT_NODE_ORDER_OR_COVERAGE_MISMATCH", f"{start}:{stop}")
    return rows


# Checkpoint files that could not be parsed on resume (e.g. truncated by a crash under an older non-atomic writer).
# They are renamed ``*.corrupt-<stamp>`` (never deleted), listed in the receipt, and the chunk is recomputed.
QUARANTINED: list[dict[str, Any]] = []
_COMMIT_KEYS = ("schema", "chunk_id", "unit_start", "unit_stop", "rows", "rows_chunk")


def _quarantine(path: Path, reason: str) -> None:
    target = path.with_name(f"{path.name}.corrupt-{utc_stamp()}-{uuid.uuid4().hex[:6]}")
    os.replace(path, target)
    QUARANTINED.append({"path": str(path), "moved_to": str(target), "bytes": target.stat().st_size, "reason": reason,
                        "utc": utc_now()})


def _load_record_or_quarantine(path: Path, required: tuple[str, ...] = ()) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        record = json.loads(path.read_bytes().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        _quarantine(path, "UNPARSEABLE_OR_TRUNCATED")
        return None
    if not isinstance(record, dict) or any(key not in record for key in required):
        _quarantine(path, "REQUIRED_KEYS_MISSING")
        return None
    return record


def _write_record(path: Path, value: dict[str, Any]) -> None:
    """Atomic write-once (temp + fsync + link). An unparseable leftover at the final name is quarantined first."""
    try:
        write_once_json(path, value, pretty=False)
    except GateFail as exc:
        if exc.code != "IMMUTABLE_FILE_CONFLICT" or _load_record_or_quarantine(path) is not None:
            raise
        write_once_json(path, value, pretty=False)


def _verified_chunk(attempt: Path, chunk_id: int) -> dict[str, Any] | None:
    commit = attempt / "checkpoints" / f"commit-{chunk_id:06d}.json"
    record = _load_record_or_quarantine(commit, _COMMIT_KEYS)
    if record is None:
        return None
    if record["chunk_id"] != chunk_id or not isinstance(record["rows_chunk"], dict) or "sha256" not in record["rows_chunk"]:
        _quarantine(commit, "COMMIT_RECORD_INCONSISTENT")
        return None
    part = attempt / record["rows_chunk"]["path"]
    if not part.is_file() or sha256_file(part) != record["rows_chunk"]["sha256"]:
        raise GateFail("CHECKPOINT_HASH_MISMATCH", str(part))
    return record


def _commit_chunk(attempt: Path, chunk_id: int, start: int, stop: int, rows: list[dict[str, Any]], manifest_sha: str, total: int) -> None:
    from cell_runner import _atomic_write, _jsonl_bytes, _preserve_orphan  # noqa: PLC0415

    part = attempt / "checkpoints" / "rows" / f"rows-{chunk_id:06d}.jsonl"
    _preserve_orphan(part)
    try:
        payload = _jsonl_bytes(rows)
    except ValueError as exc:
        raise GateFail("OUTPUT_NON_FINITE_VALUE", str(exc)) from exc
    except TypeError as exc:
        raise GateFail("OUTPUT_NOT_JSON_SERIALISABLE", str(exc)) from exc
    _atomic_write(part, payload)
    _write_record(attempt / "checkpoints" / f"commit-{chunk_id:06d}.json", {
        "schema": CHUNK_SCHEMA, "chunk_id": chunk_id, "unit_start": start, "unit_stop": stop, "rows": len(rows),
        "rows_chunk": {"path": str(part.relative_to(attempt)), "sha256": sha256_file(part)},
    })
    _write_record(attempt / "resume_states" / f"state-{chunk_id:06d}.json", {
        "schema": "shb-offline-resume-state/1", "manifest_sha256": manifest_sha, "committed_chunk": chunk_id,
        "next_chunk": chunk_id + 1, "total_chunks": total,
    })


def run_chunks(attempt: Path, manifest: dict[str, Any], manifest_sha: str, module, graph: dict[str, Any], guard: Guard,
               max_chunks: int | None) -> tuple[str, int, int]:
    """Return (mode, total_chunks, chunks_completed_this_process). Raises TransientIO when stopped early (tests)."""
    columns = manifest["output_columns"]
    params = manifest["parameters"]
    level = manifest["unit_level"]
    mode_path = attempt / "MODE.json"
    mode_record = _load_record_or_quarantine(mode_path, ("mode",))
    mode = mode_record["mode"] if mode_record else None
    graph_rows = None
    execution_mode = manifest.get("execution_mode")
    if execution_mode is not None:  # V3.4: verified against the config by verify_execution_mode before this call
        return _run_stream_chunks(attempt, manifest, manifest_sha, module, graph, guard, max_chunks, mode_path,
                                  mode_record, int(execution_mode["rows_per_chunk"]))
    if mode is None:
        if level == "node":
            mode = "node"
        elif level in ("edge_list", "pair"):
            mode = "graph"
        else:
            graph_rows = module.graph_level(graph, params) if callable(getattr(module, "graph_level", None)) else None
            mode = "node" if graph_rows is None else "graph"
        _write_record(mode_path, {"mode": mode, "unit_level": level})
    completed = 0
    if mode == "graph":
        if _verified_chunk(attempt, 0) is None:
            guard.check()
            if graph_rows is None:
                graph_rows = module.graph_level(graph, params)
            if graph_rows is None:
                raise GateFail("GRAPH_LEVEL_RETURNED_NONE_FOR_GRAPH_MODE", level)
            rows = _validate_rows(graph_rows, columns, graph, None, None)
            guard.check()
            _commit_chunk(attempt, 0, 0, len(rows), rows, manifest_sha, 1)
            completed = 1
        return mode, 1, completed
    n = len(graph["node_ids"])
    size = int(manifest["resource_limits"]["checkpoint_chunk_nodes"])
    total = max(1, (n + size - 1) // size)
    for chunk_id in range(total):
        guard.check()
        start, stop = chunk_id * size, min(n, (chunk_id + 1) * size)
        existing = _verified_chunk(attempt, chunk_id)
        if existing is not None:
            if (existing["unit_start"], existing["unit_stop"]) != (start, stop):
                raise GateFail("CHECKPOINT_RANGE_MISMATCH", str(chunk_id))
            continue
        if max_chunks is not None and completed >= max_chunks:
            raise TransientIO("STOPPED_AFTER_CHECKPOINT_FOR_TEST", f"{completed} chunks")
        rows = _validate_rows(module.compute_chunk(graph, list(range(start, stop)), params), columns, graph, start, stop)
        guard.check()
        _commit_chunk(attempt, chunk_id, start, stop, rows, manifest_sha, total)
        completed += 1
    return mode, total, completed


def _run_stream_chunks(attempt: Path, manifest: dict[str, Any], manifest_sha: str, module, graph: dict[str, Any],
                       guard: Guard, max_chunks: int | None, mode_path: Path, mode_record: dict[str, Any] | None,
                       rows_per_chunk: int) -> tuple[str, int, int]:
    """V3.4 streaming graph mode: the plugin's compute_chunk on the deterministic ego-range plan, one atomic,
    hash-verified commit per range (same checkpoint protocol as node mode; resumable)."""
    columns = manifest["output_columns"]
    params = manifest["parameters"]
    plan = stream.ego_block_plan(graph, rows_per_chunk)
    plan_sha = stream.plan_sha256(plan)
    if mode_record is None:
        _write_record(mode_path, {"mode": stream.STREAM_MODE, "unit_level": manifest["unit_level"],
                                  "rows_per_chunk": rows_per_chunk, "plan_sha256": plan_sha, "chunks": len(plan)})
    elif mode_record.get("mode") != stream.STREAM_MODE or mode_record.get("plan_sha256") != plan_sha:
        raise GateFail("STREAM_PLAN_CHANGED_SINCE_FIRST_PROCESS", f"{mode_record.get('mode')}:{mode_record.get('plan_sha256')}")
    total = len(plan)
    completed = 0
    for chunk_id, (start, stop) in enumerate(plan):
        guard.check()
        existing = _verified_chunk(attempt, chunk_id)
        if existing is not None:
            if (existing["unit_start"], existing["unit_stop"]) != (start, stop):
                raise GateFail("CHECKPOINT_RANGE_MISMATCH", str(chunk_id))
            continue
        if max_chunks is not None and completed >= max_chunks:
            raise TransientIO("STOPPED_AFTER_CHECKPOINT_FOR_TEST", f"{completed} chunks")
        rows = _validate_rows(module.compute_chunk(graph, list(range(start, stop)), params), columns, graph, None, None)
        guard.check()
        _commit_chunk(attempt, chunk_id, start, stop, rows, manifest_sha, total)
        del rows
        completed += 1
    return stream.STREAM_MODE, total, completed


def _merge_stream(attempt: Path, total: int, columns: list[str]) -> tuple[Any, list[dict[str, Any]]]:
    """V3.4 streaming merge: same output files, same canonical content sha256, byte-identical parquet; rows are
    returned as a lazy, re-hashed RowsView (see shb_streaming)."""
    parts = []
    for chunk_id in range(total):
        record = _verified_chunk(attempt, chunk_id)
        if record is None:
            raise GateFail("MISSING_CHECKPOINT", str(chunk_id))
        parts.append((attempt / record["rows_chunk"]["path"], record["rows_chunk"]["sha256"], int(record["rows"])))
    rows_path = attempt / "results" / ROWS_NAME
    parquet_path = attempt / "results" / PARQUET_NAME
    rows, content_sha, count = stream.merge_stream(parts, columns, rows_path, parquet_path)
    outputs = [
        {"kind": "rows_jsonl_gz", "path": str(rows_path), "bytes": rows_path.stat().st_size, "sha256": sha256_file(rows_path),
         "canonical_content_sha256": content_sha, "canonical_content": "canonical JSON lines (sorted keys), gzip mtime=0",
         "rows": count},
        {"kind": "result_parquet", "path": str(parquet_path), "bytes": parquet_path.stat().st_size, "sha256": sha256_file(parquet_path),
         "canonical_content_sha256": content_sha, "canonical_content": "same rows as rows_jsonl_gz; zstd parquet, column order = OUTPUT_COLUMNS",
         "rows": count},
    ]
    return rows, outputs


def merge_and_table(attempt: Path, total: int, columns: list[str], graph: dict[str, Any], mode: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    from cell_runner import _atomic_write  # noqa: PLC0415

    if mode == stream.STREAM_MODE:
        return _merge_stream(attempt, total, columns)
    parts = []
    for chunk_id in range(total):
        record = _verified_chunk(attempt, chunk_id)
        if record is None:
            raise GateFail("MISSING_CHECKPOINT", str(chunk_id))
        parts.append((attempt / record["rows_chunk"]["path"]).read_bytes())
    merged = b"".join(parts)
    content_sha = sha256_bytes(merged)
    rows_path = attempt / "results" / ROWS_NAME
    _atomic_write(rows_path, gzip.compress(merged, compresslevel=6, mtime=0))
    rows = [json.loads(line) for line in merged.decode("utf-8").splitlines() if line.strip()]
    del merged, parts
    keys = [row[columns[0]] for row in rows]
    if len(set(map(json.dumps, keys))) != len(keys):
        raise GateFail("OUTPUT_UNIT_ID_NOT_UNIQUE")
    if columns[0] == "node_id" and mode == "node" and keys != list(graph["node_ids"]):
        raise GateFail("OUTPUT_NODE_COVERAGE_MISMATCH")
    try:
        table = pa.table({c: pa.array([row[c] for row in rows]) for c in columns})
    except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
        raise GateFail("OUTPUT_SCHEMA_TYPE_INCONSISTENT", str(exc)) from exc
    parquet_path = attempt / "results" / PARQUET_NAME
    temp = parquet_path.with_name(f"{PARQUET_NAME}.tmp-{uuid.uuid4().hex}")
    pq.write_table(table, temp, compression="zstd", use_dictionary=False, write_statistics=False)
    os.replace(temp, parquet_path)
    outputs = [
        {"kind": "rows_jsonl_gz", "path": str(rows_path), "bytes": rows_path.stat().st_size, "sha256": sha256_file(rows_path),
         "canonical_content_sha256": content_sha, "canonical_content": "canonical JSON lines (sorted keys), gzip mtime=0",
         "rows": len(rows)},
        {"kind": "result_parquet", "path": str(parquet_path), "bytes": parquet_path.stat().st_size, "sha256": sha256_file(parquet_path),
         "canonical_content_sha256": content_sha, "canonical_content": "same rows as rows_jsonl_gz; zstd parquet, column order = OUTPUT_COLUMNS",
         "rows": len(rows)},
    ]
    return rows, outputs


def run_oracle(module, graph: dict[str, Any], rows: list[dict[str, Any]], manifest: dict[str, Any], attempt: Path) -> dict[str, Any]:
    from cell_runner import _atomic_write  # noqa: PLC0415

    try:
        result = module.oracle(graph, rows, manifest["parameters"], sample_seed=int(manifest["oracle_sample_seed"]))
    except (MemoryError, OSError):
        raise
    except Exception as exc:  # noqa: BLE001  an oracle that crashes is not a pass
        result = {"status": "EXCEPTION", "exception": f"{type(exc).__name__}: {exc}"[:2000]}
    report = {"schema": "shb-offline-oracle-report/1", "created_utc": utc_now(), "rows_checked_against": len(rows),
              "oracle": result if isinstance(result, dict) else {"status": "INVALID_RETURN", "repr": repr(result)[:500]}}
    _atomic_write(attempt / "results" / ORACLE_NAME, (json.dumps(report, sort_keys=True, indent=2, default=str) + "\n").encode("utf-8"))
    if not isinstance(result, dict):
        raise OracleFail("ORACLE_RESULT_NOT_DICT")
    if result.get("status") == "EXCEPTION":
        raise OracleFail("ORACLE_EXCEPTION", result["exception"])
    required = min(int(manifest["oracle_min_units"]), len(rows))
    checked = result.get("checked_units")
    if result.get("status") != "PASS":
        raise OracleFail("ORACLE_STATUS_FAIL", json.dumps(result, default=str)[:2000])
    if not isinstance(checked, int) or checked < required:
        raise OracleFail("ORACLE_COVERAGE_INSUFFICIENT", f"{checked} < {required}")
    err, tol = result.get("max_abs_error"), result.get("tolerance")
    if not isinstance(err, (int, float)) or not isinstance(tol, (int, float)) or not err <= tol:
        raise OracleFail("ORACLE_ERROR_ABOVE_TOLERANCE", f"{err} > {tol}")
    return result


# ---------------------------------------------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------------------------------------------

def _method_gate_record(manifest: dict[str, Any]) -> dict[str, Any]:
    rb = manifest["registry_binding"]
    grant = rb.get("addendum") or {}
    return {"gate_source": rb.get("gate_source", "REGISTRY"), "registry_sha256": rb.get("sha256"),
            "addendum_path": grant.get("addendum_path"), "addendum_sha256": grant.get("addendum_sha256"),
            "addendum_row_sha256": grant.get("addendum_row_sha256")}


def _process_index(attempt: Path) -> int:
    index = 1
    while True:
        marker = attempt / "processes" / f"process-{index:03d}.json"
        try:
            marker.parent.mkdir(parents=True, exist_ok=True)
            with marker.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps({"pid": os.getpid(), "started_utc": utc_now()}) + "\n")
            return index
        except FileExistsError:
            index += 1


def execute(cfg: dict[str, Any], manifest_path: Path, run_id: str, max_chunks: int | None) -> tuple[int, dict[str, Any]]:
    ensure_p0_importable(cfg)
    started_utc = utc_now()
    t0 = time.perf_counter()
    raw = read_json(manifest_path)
    method_id, window_id = safe_component(str(raw.get("method_id"))), safe_component(str(raw.get("window_id")))
    group = safe_component(str(raw.get("cell_group") or method_id))
    if run_id not in raw.get("run_ids", []):
        raise GateFail("RUN_ID_NOT_DECLARED_IN_MANIFEST", run_id)
    attempt = ensure_under_root(cfg, cells.attempt_dir(root(cfg), group, window_id, run_id))
    attempt.mkdir(parents=True, exist_ok=True)
    receipt_path = attempt / cells.EXEC_RECEIPT_NAME
    state: dict[str, Any] = {"attempt": attempt, "process_index": None, "guard": None}
    try:
        manifest, manifest_sha, evidence = verify_gates(cfg, manifest_path)
        if receipt_path.is_file():
            existing = read_json(receipt_path)
            if existing.get("manifest_sha256") != manifest_sha or existing.get("status") != "PASS_PLUGIN_CELL_EXECUTION":
                raise GateFail("IMMUTABLE_EXECUTION_RECEIPT_CONFLICT")
            verify_records(existing["output_hashes"], "OUTPUT")
            return EXIT_PASS, existing
        lock = acquire_attempt_lock(attempt)
        try:
            return _run_locked(cfg, manifest, manifest_path, manifest_sha, evidence, attempt, run_id, max_chunks, started_utc, t0, state)
        finally:
            try:
                lock.unlink()
            except FileNotFoundError:
                pass
    except Exception as exc:  # noqa: BLE001  every failure becomes a classified, append-only receipt
        code, status, reason = classify_exception(exc)
        failure = {
            "schema": "shb-offline-cell-failure-receipt/1",
            "status": status, "exit_code": code, "code": reason, "message": str(exc)[:4000],
            "traceback": traceback.format_exc()[-6000:], "run_id": run_id, "manifest_path": str(manifest_path),
            "method_id": method_id, "window_id": window_id, "started_utc": started_utc, "finished_utc": utc_now(),
            "peak_rss_bytes": state["guard"].peak_rss if state["guard"] else None,
            "checkpoint_files_quarantined": list(QUARANTINED),
        }
        index = state["process_index"] or _process_index(attempt)
        write_once_json(attempt / f"FAILURE_RECEIPT_{index:03d}.json", failure)
        return code, failure


def _run_locked(cfg, manifest, manifest_path, manifest_sha, evidence, attempt, run_id, max_chunks, started_utc, t0, state):
    state["process_index"] = _process_index(attempt)
    _write_record(attempt / "ATTEMPT_CONTRACT.json", {
        "schema": "shb-offline-attempt-contract/1", "run_id": run_id, "manifest_sha256": manifest_sha,
        "binding_sha256": manifest["binding_sha256"], "method_id": manifest["method_id"], "window_id": manifest["window_id"],
    })
    affinity_before, affinity_after = pin_single_cpu()
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)

    def on_breach(reason: str) -> None:
        try:
            write_once_json(attempt / f"FAILURE_RECEIPT_{state['process_index']:03d}.json", {
                "schema": "shb-offline-cell-failure-receipt/1", "status": "RESOURCE_EXCEEDED", "exit_code": EXIT_RESOURCE_EXCEEDED,
                "code": "RESOURCE_LIMIT_EXCEEDED_WATCHDOG", "message": reason, "run_id": run_id,
                "manifest_path": str(manifest_path), "finished_utc": utc_now(),
            })
        except Exception:  # noqa: BLE001  the hard exit must happen regardless
            pass

    limits = cells.effective_limits(cfg, manifest)
    with Guard(limits, on_breach) as guard:
        state["guard"] = guard
        module = load_plugin_for(cfg, manifest)
        stream.verify_execution_mode(cfg, manifest, module)  # V3.4: recorded mode == authorised mode, fail closed
        t_load = time.perf_counter()
        expectation = manifest["graph_expectation"]
        if expectation.get("source") == bind.SIDECAR_LANE_SOURCE:  # fail closed before any large read
            est_load = bind.sidecar.estimate_load_bytes(cfg, expectation)
            if est_load > int(limits["max_rss_bytes"]):
                raise ResourceExceeded("GRAPH_LOAD_ESTIMATE_ABOVE_RSS_CAP", f"est={est_load},cap={limits['max_rss_bytes']}")
        base_graph = bind.load_graph(cfg, expectation, manifest["window_id"])
        graph = plug.plugin_graph(module, base_graph, manifest["window_id"], manifest["network_fingerprint_sha256"])
        attached = plug.attached_input_records(graph, set(base_graph) | plug.GRAPH_BASE_KEYS)
        if sorted((r["path"], r["sha256"]) for r in attached) != sorted((r["path"], r["sha256"]) for r in manifest.get("attached_domain_inputs", [])):
            raise GateFail("ATTACHED_DOMAIN_INPUTS_CHANGED_SINCE_PREPARE")
        failures = plug.run_domain_check(module, graph)
        if failures:
            raise GateFail("DOMAIN_CHECK_FAIL", ";".join(failures))
        graph_load_seconds = time.perf_counter() - t_load
        guard.check()
        t_compute = time.perf_counter()
        mode, total, completed = run_chunks(attempt, manifest, manifest_sha, module, graph, guard, max_chunks)
        require_free_disk(root(cfg), int(manifest.get("resource_estimate", {}).get("est_output_bytes", 0)),
                          int(cfg["disk_reserve_bytes"]), "cell_exec final outputs")  # checkpoints kept: resumable
        rows, outputs = merge_and_table(attempt, total, manifest["output_columns"], graph, mode)
        compute_seconds = time.perf_counter() - t_compute
        guard.check()
        t_oracle = time.perf_counter()
        oracle = run_oracle(module, graph, rows, manifest, attempt)
        oracle_seconds = time.perf_counter() - t_oracle
        guard.check()
        usage = guard.usage()
        io_counters = _io_counters()
    _write_record(attempt / "resume_states" / "FINAL.json", {
        "schema": "shb-offline-resume-state/1", "manifest_sha256": manifest_sha, "committed_chunks": total,
        "total_chunks": total, "status": "COMPLETE",
    })
    receipt = {
        "schema": "shb-offline-plugin-execution-receipt/1",
        "status": "PASS_PLUGIN_CELL_EXECUTION",
        "method_id": manifest["method_id"], "window_id": manifest["window_id"], "cell_kind": manifest["cell_kind"],
        "cell_group": cells.group_of(manifest), "network_layer": cells.layer_of(manifest),
        "method_gate": _method_gate_record(manifest),
        "queue_cell_id": manifest["queue_binding"].get("queue_cell_id"), "run_id": run_id,
        "manifest_path": str(manifest_path), "manifest_sha256": manifest_sha, "binding_sha256": manifest["binding_sha256"],
        "plugin_sha256": manifest["plugin"]["sha256"], "plugin_version": manifest["plugin"]["plugin_version"],
        "parameter_sha256": manifest["parameter_sha256"],
        "network_fingerprint_sha256": manifest["network_fingerprint_sha256"],
        "cohort_fingerprint_sha256": manifest["cohort_fingerprint_sha256"],
        **{k: evidence[k] for k in ("verified_inputs", "verified_code", "resource_preflight_sha256", "pre_run_contract_sha256")},
        "attached_domain_inputs": attached,
        "unit_level": manifest["unit_level"], "execution_mode": mode, "total_chunks": total,
        "execution_mode_contract": manifest.get("execution_mode"),
        "row_count": len(rows), "output_hashes": outputs, "oracle": oracle,
        "oracle_report": {"path": str(attempt / "results" / ORACLE_NAME), "sha256": sha256_file(attempt / "results" / ORACLE_NAME)},
        "timings": {"started_utc": started_utc, "finished_utc": utc_now(), "wall_seconds": usage["wall"],
                    "cpu_seconds": usage["cpu"], "graph_load_seconds": graph_load_seconds,
                    "compute_seconds": compute_seconds, "oracle_seconds": oracle_seconds,
                    "process_wall_seconds": time.perf_counter() - t0},
        "resource_usage": {"peak_rss_bytes": guard.peak_rss, "limits": limits,
                           "suspended_seconds_not_charged": round(guard.suspended_seconds, 3),
                           "cpu_affinity_before": affinity_before, "cpu_affinity_enforced": affinity_after,
                           "parallel_workers": 1, "completed_chunks_this_process": completed,
                           "process_index": state["process_index"], "io_counters": io_counters},
        "checkpoint_files_quarantined": list(QUARANTINED),
        "production_graph": bool(manifest["production_graph"]),
        "synthetic_data_used": not bool(manifest["production_graph"]),
    }
    write_once_json(attempt / cells.EXEC_RECEIPT_NAME, receipt)
    return EXIT_PASS, receipt


def _io_counters() -> dict[str, int] | None:
    """Process disk/other I/O so far (psutil; read/write bytes and counts) -- V3.4 measurement, informational."""
    try:
        counters = psutil.Process().io_counters()
    except (AttributeError, psutil.Error):
        return None
    return {k: int(getattr(counters, k)) for k in ("read_bytes", "write_bytes", "read_count", "write_count", "other_bytes")
            if hasattr(counters, k)}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Execute one hash-bound plugin cell.")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config")
    parser.add_argument("--max-chunks-this-process", type=int, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if not RUN_ID_RE.fullmatch(args.run_id):
        emit({"status": "GATE_FAIL", "code": "RUN_ID_INVALID"})
        return 3
    try:
        cfg = load_config(args.config)
        code, record = execute(cfg, Path(args.manifest), args.run_id, args.max_chunks_this_process)
    except Exception as exc:  # noqa: BLE001  failures before an attempt dir exists
        code, status, reason = classify_exception(exc)
        emit({"status": status, "code": reason, "message": str(exc)[:2000]})
        return code
    emit({"status": record.get("status"), "code": record.get("code"), "run_id": args.run_id,
          "exit_code": code, "output_hashes": record.get("output_hashes")})
    return code


if __name__ == "__main__":
    raise SystemExit(main())
