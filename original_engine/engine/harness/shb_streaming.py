"""V3.4 CANDIDATE (staging, round 12 R12-RES): exact streaming graph mode for authorised pair-level plugins.

Why: in the V3.3 harness a pair-level plugin (unit_level "pair") always runs in "graph" mode -- ONE graph_level() call
returns every output row as a Python dict, the rows are serialised into one JSONL buffer, then merge_and_table holds
the merged bytes, a second json.loads read-back list of all rows and a pyarrow table built from Python lists at the
same time.  On CPC_group_projection (8.3M-40.5M pairs) this is 12.8-48 GB and exceeds the 12 GiB cap.

What changes (nothing in any plugin, native routine or formula):
  * execution: the plugin's own ``compute_chunk(graph, ego_indices, parameters)`` is called on consecutive ego-node
    ranges [start, stop) (lower node index of the pair in the range).  For the authorised plugins compute_chunk and
    graph_level are the same function (``_bridge_cooc_common.pair_rows``) over ``range(n)`` vs a sub-range, so the
    concatenated chunk rows are the graph_level rows in the same order.  Ranges are planned deterministically from the
    graph so that each chunk holds at most ``rows_per_chunk`` pairs (a single ego above the budget gets its own chunk);
    every chunk is committed with the existing atomic, hash-verified checkpoint protocol (resumable).
  * merge: one pass over the committed parts in order computes the canonical content sha256 of the concatenation, the
    gzip container, the per-column type signature, the unit-id uniqueness check and the parquet row groups; rows are
    never all held in memory.  The parquet schema equals what ``pa.table({c: pa.array(all values)})`` infers (proved
    by construction below, verified by tests and by parity on accepted cells); row groups are exactly 1,048,576 rows
    like ``pq.write_table``'s default, so RESULT.parquet is byte-identical.
  * oracle: the plugin's own oracle receives a read-only lazy Sequence (``RowsView``) that re-parses the committed,
    re-hashed JSONL parts; values are the same dicts the V3.3 read-back produced.

Identity contract (R12-RES point 3): decompressed canonical content sha256 and the parquet file sha256 are the
identity of a result.  The gzip CONTAINER bytes of RESULT_ROWS.jsonl.gz can differ from ``gzip.compress`` of the whole
buffer when the content is fed in more than one write: this Python links zlib-ng (zlib.ZLIB_RUNTIME_VERSION
1.3.1.zlib-ng), whose deflate output depends on input call boundaries.  The decompressed bytes are identical (tested);
accept_cells already verifies the gz by its decompressed content sha256.
"""
from __future__ import annotations

import bisect
import hashlib
import json
import os
import uuid
import zlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Iterator

from shb_io import GateFail

EXECUTION_MODE_STREAMING = "STREAMING_PAIR_CHUNKS/1"
STREAM_MODE = "pair_stream"                 # MODE.json value of an attempt executed in streaming mode
PARQUET_ROW_GROUP = 1024 * 1024             # pyarrow.parquet.write_table default row_group_size (pyarrow 23)
CFG_KEY = "streaming_graph_mode"
_SCALAR_TYPES = (type(None), bool, int, float, str)


# ---------------------------------------------------------------------------------------------------------------
# Authorisation (bound into the manifest core by prepare_cells, re-verified by cell_exec)
# ---------------------------------------------------------------------------------------------------------------

def execution_mode_for(cfg: dict[str, Any], method_id: str, plugin_sha256: str, unit_level: str,
                       network_source: str | None) -> dict[str, Any] | None:
    """The streaming execution-mode record for this cell, or None (legacy V3.3 execution).

    Streaming applies only to pair-level plugins listed in ``cfg[streaming_graph_mode][methods]`` with exactly this
    plugin sha256, on the listed network sources (sidecar lanes)."""
    settings = cfg.get(CFG_KEY) or {}
    methods = settings.get("methods") or {}
    if unit_level != "pair" or methods.get(method_id) != plugin_sha256:
        return None
    if network_source not in (settings.get("network_sources") or []):
        return None
    rows_per_chunk = int(settings["rows_per_chunk"])
    if rows_per_chunk <= 0:
        raise GateFail("STREAMING_ROWS_PER_CHUNK_INVALID", str(rows_per_chunk))
    helpers = settings.get("helpers") or {}
    for name, expected in sorted(helpers.items()):  # pair_rows / oracle live in pinned helpers: any edit voids streaming
        path = Path(cfg["methods_dir"]) / name
        if not path.is_file() or _sha256_file(path) != expected:
            raise GateFail("STREAMING_HELPER_SHA256_MISMATCH", name)
    return {"mode": EXECUTION_MODE_STREAMING, "rows_per_chunk": rows_per_chunk, "helpers": dict(sorted(helpers.items()))}


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_execution_mode(cfg: dict[str, Any], manifest: dict[str, Any], module: Any) -> dict[str, Any] | None:
    """Fail closed unless the manifest's recorded execution mode equals what the configuration authorises now."""
    recorded = manifest.get("execution_mode")
    expected = execution_mode_for(cfg, manifest["method_id"], manifest["plugin"]["sha256"], manifest["unit_level"],
                                  (manifest.get("graph_expectation") or {}).get("source"))
    if recorded != expected:
        raise GateFail("EXECUTION_MODE_MISMATCH", f"manifest={recorded!r},config={expected!r}")
    if expected is not None:
        if not callable(getattr(module, "compute_chunk", None)):
            raise GateFail("STREAMING_PLUGIN_HAS_NO_COMPUTE_CHUNK", manifest["method_id"])
        if manifest["output_columns"][0] == "node_id":
            raise GateFail("STREAMING_NODE_LEVEL_OUTPUT_NOT_SUPPORTED", manifest["method_id"])
    return expected


# ---------------------------------------------------------------------------------------------------------------
# Deterministic ego-range plan
# ---------------------------------------------------------------------------------------------------------------

def ego_block_plan(graph: dict[str, Any], rows_per_chunk: int) -> list[tuple[int, int]]:
    """Consecutive node ranges [start, stop) covering 0..n; each holds <= rows_per_chunk upper pairs (j > i), except
    a range of one node whose own upper degree exceeds the budget.  n == 0 -> [(0, 0)] (one empty chunk)."""
    adjacency = graph["adjacency"]
    n = len(graph["node_ids"])
    if n == 0:
        return [(0, 0)]
    plan: list[tuple[int, int]] = []
    start, acc = 0, 0
    for i in range(n):
        nbrs = adjacency[i]
        upper = len(nbrs) - bisect.bisect_right(nbrs, i)
        if i > start and acc + upper > rows_per_chunk:
            plan.append((start, i))
            start, acc = i, 0
        acc += upper
    plan.append((start, n))
    return plan


def plan_sha256(plan: list[tuple[int, int]]) -> str:
    return hashlib.sha256(json.dumps(plan, separators=(",", ":")).encode("ascii")).hexdigest()


# ---------------------------------------------------------------------------------------------------------------
# Writers
# ---------------------------------------------------------------------------------------------------------------

class GzipStream:
    """gzip level 6 written incrementally; header normalised like ``gzip.compress(data, 6, mtime=0)`` (mtime 0,
    OS byte 255, XFL from zlib).  Decompressed bytes are identical to the one-shot container (see module docstring)."""

    def __init__(self, path: Path, level: int = 6) -> None:
        self.path = path
        self.temp = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex}")
        self.temp.parent.mkdir(parents=True, exist_ok=True)
        self.stream = self.temp.open("xb")
        self.z = zlib.compressobj(level, zlib.DEFLATED, 31)
        self.head = bytearray()
        self.head_done = False

    def _emit(self, out: bytes) -> None:
        if not out:
            return
        if not self.head_done:
            self.head.extend(out)
            if len(self.head) < 10:
                return
            self.head[4:8] = (0).to_bytes(4, "little")
            self.head[9] = 255
            out, self.head_done = bytes(self.head), True
        self.stream.write(out)

    def write(self, data: bytes) -> None:
        self._emit(self.z.compress(data))

    def close(self) -> None:
        self._emit(self.z.flush())
        if not self.head_done:
            raise GateFail("GZIP_STREAM_HEADER_INCOMPLETE")
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.stream.close()
        os.replace(self.temp, self.path)

    def abort(self) -> None:
        try:
            self.stream.close()
        finally:
            if self.temp.exists():
                self.temp.unlink()


class ParquetStream:
    """zstd, no dictionary, no statistics, row groups of exactly PARQUET_ROW_GROUP rows (last one shorter): the same
    file ``pq.write_table(table, compression='zstd', use_dictionary=False, write_statistics=False)`` writes."""

    def __init__(self, path: Path, columns: list[str], schema) -> None:
        self.path, self.columns, self.schema = path, columns, schema
        self.temp = path.with_name(f"{path.name}.tmp-{uuid.uuid4().hex}")
        self.pending: list[Any] = []
        self.pending_rows = 0
        self.writer = None

    def add(self, rows: list[dict[str, Any]]) -> None:
        import pyarrow as pa  # noqa: PLC0415

        if not rows:
            return
        arrays = [pa.array([row[c] for row in rows], type=self.schema.field(c).type) for c in self.columns]
        table = pa.Table.from_arrays(arrays, schema=self.schema)
        self.pending.append(table)
        self.pending_rows += table.num_rows
        while self.pending_rows >= PARQUET_ROW_GROUP:
            self._flush(PARQUET_ROW_GROUP)

    def _flush(self, nrows: int) -> None:
        import pyarrow as pa  # noqa: PLC0415
        import pyarrow.parquet as pq  # noqa: PLC0415

        table = pa.concat_tables(self.pending)
        head, tail = table.slice(0, nrows), table.slice(nrows)
        if self.writer is None:
            self.writer = pq.ParquetWriter(self.temp, self.schema, compression="zstd", use_dictionary=False,
                                           write_statistics=False)
        self.writer.write_table(head.combine_chunks(), row_group_size=PARQUET_ROW_GROUP)
        self.pending = [tail] if tail.num_rows else []
        self.pending_rows = tail.num_rows

    def close(self) -> None:
        import pyarrow as pa  # noqa: PLC0415
        import pyarrow.parquet as pq  # noqa: PLC0415

        if self.pending_rows:
            self._flush(self.pending_rows)
        if self.writer is None:  # zero rows: the same empty table pq.write_table writes
            pq.write_table(pa.Table.from_arrays([pa.array([], type=f.type) for f in self.schema], schema=self.schema),
                           self.temp, compression="zstd", use_dictionary=False, write_statistics=False)
        else:
            self.writer.close()
        os.replace(self.temp, self.path)

    def abort(self) -> None:
        if self.writer is not None:
            try:
                self.writer.close()
            except Exception:  # noqa: BLE001  best effort on the failure path only
                pass
        if self.temp.exists():
            self.temp.unlink()


# ---------------------------------------------------------------------------------------------------------------
# Global type inference without holding the rows
# ---------------------------------------------------------------------------------------------------------------

class TypeSignature:
    """Per column: one representative value per Python scalar type seen (ints: the minimum and maximum).

    For columns whose values are drawn from {None, int, float, str} and from {None, bool}, ``pa.array(values)`` infers
    its type from the SET of value kinds (tested in both orders, incl. randomised property tests); for ints the value
    range only decides overflow.  The inferred type of the representatives therefore equals the inferred type of the
    full column, and an inference error on the representatives is an error on the full column (the harness maps
    ArrowInvalid/ArrowTypeError to OUTPUT_SCHEMA_TYPE_INCONSISTENT exactly like V3.3).  A column mixing bool with
    int/float is refused (STREAMING_BOOL_NUMERIC_MIX_UNSUPPORTED): pyarrow resolves that mix by value order."""

    def __init__(self, columns: list[str]) -> None:
        self.columns = columns
        self.reps: dict[str, dict[type, Any]] = {c: {} for c in columns}

    def update(self, rows: list[dict[str, Any]]) -> None:
        for c in self.columns:
            reps = self.reps[c]
            for row in rows:
                value = row[c]
                kind = type(value)
                if kind not in _SCALAR_TYPES:
                    raise GateFail("STREAMING_NON_SCALAR_COLUMN", f"{c}:{kind.__name__}")
                if kind is int:
                    lo, hi = reps.get("int_min"), reps.get("int_max")
                    if lo is None or value < lo:
                        reps["int_min"] = value
                    if hi is None or value > hi:
                        reps["int_max"] = value
                elif kind not in reps:
                    reps[kind] = value

    def representatives(self, column: str) -> list[Any]:
        reps = self.reps[column]
        out = [v for k, v in reps.items() if k not in ("int_min", "int_max")]
        out += [reps[k] for k in ("int_min", "int_max") if k in reps]
        return out

    def schema(self):
        import pyarrow as pa  # noqa: PLC0415

        for c in self.columns:  # pyarrow's bool-vs-number inference depends on value ORDER (tested): not reproducible
            kinds = set(self.reps[c])
            if bool in kinds and kinds & {float, "int_min", "int_max"}:
                raise GateFail("STREAMING_BOOL_NUMERIC_MIX_UNSUPPORTED", c)
        try:
            return pa.schema([pa.field(c, pa.array(self.representatives(c)).type) for c in self.columns])
        except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
            raise GateFail("OUTPUT_SCHEMA_TYPE_INCONSISTENT", str(exc)) from exc


# ---------------------------------------------------------------------------------------------------------------
# Lazy rows for the oracle
# ---------------------------------------------------------------------------------------------------------------

def _parse(payload: bytes) -> list[dict[str, Any]]:
    return [json.loads(line) for line in payload.decode("utf-8").splitlines() if line.strip()]


class RowsView(Sequence):
    """Read-only sequence of the merged rows, parsed lazily from the committed parts; every part is re-hashed when it
    is read and must equal its commit sha256 (fail closed: CHECKPOINT_HASH_MISMATCH)."""

    def __init__(self, parts: list[tuple[Path, str, int]]) -> None:
        self._parts = list(parts)
        self._offsets = [0]
        for _path, _sha, rows in self._parts:
            self._offsets.append(self._offsets[-1] + int(rows))
        self._cache: tuple[int, list[dict[str, Any]]] | None = None

    def _load(self, k: int) -> list[dict[str, Any]]:
        if self._cache is not None and self._cache[0] == k:
            return self._cache[1]
        path, sha, rows = self._parts[k]
        payload = path.read_bytes()
        if hashlib.sha256(payload).hexdigest() != sha:
            raise GateFail("CHECKPOINT_HASH_MISMATCH", str(path))
        parsed = _parse(payload)
        if len(parsed) != int(rows):
            raise GateFail("CHECKPOINT_ROW_COUNT_MISMATCH", str(path))
        self._cache = (k, parsed)
        return parsed

    def __len__(self) -> int:
        return self._offsets[-1]

    def __iter__(self) -> Iterator[dict[str, Any]]:
        for k in range(len(self._parts)):
            yield from self._load(k)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        k = bisect.bisect_right(self._offsets, index) - 1
        return self._load(k)[index - self._offsets[k]]


# ---------------------------------------------------------------------------------------------------------------
# Streaming merge
# ---------------------------------------------------------------------------------------------------------------

def _unit_hash(key: Any) -> int:
    return int.from_bytes(hashlib.blake2b(json.dumps(key).encode("utf-8"), digest_size=8).digest(), "little")


def _check_unique(parts: list[tuple[Path, str, int]], key_column: str, hashes) -> None:
    """Exact: distinct 64-bit digests imply distinct keys; colliding digests are resolved by comparing the keys."""
    import numpy as np  # noqa: PLC0415

    if hashes.size < 2:
        return
    ordered = np.sort(hashes)
    dup = np.unique(ordered[1:][ordered[1:] == ordered[:-1]])
    if dup.size == 0:
        return
    wanted = set(int(x) for x in dup.tolist())
    seen: dict[int, set[str]] = {}
    for row in RowsView(parts):
        text = json.dumps(row[key_column])
        h = _unit_hash(row[key_column])
        if h in wanted:
            bucket = seen.setdefault(h, set())
            if text in bucket:
                raise GateFail("OUTPUT_UNIT_ID_NOT_UNIQUE")
            bucket.add(text)


def merge_stream(parts: list[tuple[Path, str, int]], columns: list[str], rows_path: Path,
                 parquet_path: Path) -> tuple[RowsView, str, int]:
    """Write RESULT_ROWS.jsonl.gz and RESULT.parquet from the committed parts; return (rows view, content sha, rows).

    ``parts``: (path, commit sha256, commit row count) in chunk order.  One pass writes the gzip container, the content
    digest, the type signature, the unit-id digests and (optimistically, with the schema inferred so far) the parquet
    row groups; if a later chunk widens a column type the parquet is rewritten in a second pass with the final schema,
    so the result never depends on where chunk boundaries fall."""
    import numpy as np  # noqa: PLC0415
    import pyarrow as pa  # noqa: PLC0415

    total = sum(int(rows) for _p, _s, rows in parts)
    digest = hashlib.sha256()
    gz = GzipStream(rows_path)
    signature = TypeSignature(columns)
    hashes = np.empty(total, dtype=np.uint64)
    writer: ParquetStream | None = None
    optimistic_ok = True
    filled = 0
    try:
        for path, sha, rows in parts:
            payload = path.read_bytes()
            if hashlib.sha256(payload).hexdigest() != sha:
                raise GateFail("CHECKPOINT_HASH_MISMATCH", str(path))
            digest.update(payload)
            gz.write(payload)
            parsed = _parse(payload)
            del payload
            if len(parsed) != int(rows):
                raise GateFail("CHECKPOINT_ROW_COUNT_MISMATCH", str(path))
            if not parsed:
                continue
            signature.update(parsed)
            for row in parsed:
                hashes[filled] = _unit_hash(row[columns[0]])
                filled += 1
            if optimistic_ok:
                try:
                    if writer is None:
                        writer = ParquetStream(parquet_path, columns, signature.schema())
                    writer.add(parsed)
                except GateFail:
                    raise
                except (pa.ArrowInvalid, pa.ArrowTypeError, OverflowError):
                    optimistic_ok = False  # a later chunk widened a type: rewrite below with the final schema
                    writer.abort()
                    writer = None
        gz.close()
    except BaseException:
        gz.abort()
        if writer is not None:
            writer.abort()
        raise
    if filled != total:
        raise GateFail("CHECKPOINT_ROW_COUNT_MISMATCH", f"{filled}!={total}")
    _check_unique(parts, columns[0], hashes)
    del hashes
    final_schema = signature.schema()
    if writer is not None and optimistic_ok and writer.schema.equals(final_schema):
        writer.close()
    else:
        if writer is not None:
            writer.abort()
        writer = ParquetStream(parquet_path, columns, final_schema)
        try:
            for k in range(len(parts)):
                chunk_rows = RowsView(parts)._load(k)
                try:
                    writer.add(chunk_rows)
                except (pa.ArrowInvalid, pa.ArrowTypeError) as exc:
                    raise GateFail("OUTPUT_SCHEMA_TYPE_INCONSISTENT", str(exc)) from exc
            writer.close()
        except BaseException:
            writer.abort()
            raise
    return RowsView(parts), digest.hexdigest(), total
