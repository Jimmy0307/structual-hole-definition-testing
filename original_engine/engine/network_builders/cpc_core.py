"""Pure, deterministic graph kernels for the sidecar CPC network builders.

Nothing here reads production paths or writes files. Every function works on
numpy / pyarrow arrays so it can be unit-tested on tiny synthetic incidence.

Conventions (NETWORK_ARTIFACT_CONTRACT_V1 s2):
* node_index = rank of node_id in byte-lexicographic (== code-point for ASCII) order;
* an unordered pair (u, v) with u < v is encoded as key = u * n_nodes + v (int64),
  so ascending key order == ascending (u, v) order;
* shared_patent_count = number of window patents on which both symbols occur.
"""
from __future__ import annotations

import hashlib
from typing import Iterable, Iterator, Sequence

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc

SUBCLASS_REGEX = r"^[A-HY][0-9][0-9][A-Z]"  # build_cpc.py SUBCLASS (ASCII-only input asserted)
PAIR_BLOCK = 4_000_000          # max pair keys materialised per size block
TSV_CHUNK = 2_000_000           # rows per canonical-hash chunk (keeps int32 offsets safe)


# --------------------------------------------------------------------------- windows

def window_years(window_id: str) -> list[int]:
    """Years of a canonical window id; raises on anything not in the frozen 25."""
    parts = window_id.split("_")
    if parts[0] == "year" and len(parts) == 2:
        years = [int(parts[1])]
    elif parts[0] == "pooled" and window_id == "pooled_2016_2025":
        years = list(range(2016, 2026))
    elif parts[0] in ("rolling3", "rolling5") and len(parts) == 3:
        start, end = int(parts[1]), int(parts[2])
        years = list(range(start, end + 1))
        if len(years) != int(parts[0][-1]):
            raise ValueError(f"bad rolling window {window_id}")
    else:
        raise ValueError(f"unknown window id {window_id}")
    if min(years) < 2016 or max(years) > 2025:
        raise ValueError(f"window outside 2016-2025: {window_id}")
    return years


def all_windows() -> list[str]:
    """Build order: annual, rolling3, rolling5, pooled (25 windows)."""
    out = [f"year_{y}" for y in range(2016, 2026)]
    out += [f"rolling3_{s}_{s + 2}" for s in range(2016, 2024)]
    out += [f"rolling5_{s}_{s + 4}" for s in range(2016, 2022)]
    out.append("pooled_2016_2025")
    return out


LEGACY_WINDOW_LABELS = {"2016": "year_2016"}


# --------------------------------------------------------------------------- cohort

def sorted_patent_id_sha256(sorted_ids: Iterable[str]) -> tuple[int, str]:
    """Same digest as production_cohort_window_fingerprints build_window_fingerprints.py:
    sha256 over (8-byte big-endian length || ascii bytes) for each id in sorted order."""
    h = hashlib.sha256()
    n = 0
    previous = None
    for pid in sorted_ids:
        if previous is not None and pid <= previous:
            raise ValueError("patent ids are not strictly increasing")
        b = pid.encode("ascii")
        h.update(len(b).to_bytes(8, "big"))
        h.update(b)
        previous = pid
        n += 1
    return n, h.hexdigest()


# --------------------------------------------------------------------------- symbols

def subclass_symbols(symbols: pa.Array) -> pa.Array:
    """CPC subclass = 4-char prefix of a subgroup symbol (port of build_cpc.aggregate_subclasses)."""
    if pc.all(pc.string_is_ascii(symbols)).as_py() is False:
        raise ValueError("non-ASCII CPC symbol")
    ok = pc.match_substring_regex(symbols, SUBCLASS_REGEX)
    if pc.all(ok).as_py() is False:
        bad = pc.filter(symbols, pc.invert(ok))[:3].to_pylist()
        raise ValueError(f"invalid CPC subclass prefix: {bad}")
    return pc.utf8_slice_codeunits(symbols, 0, 4)


def sorted_vocabulary(symbol_chunks: Sequence[pa.Array]) -> pa.Array:
    """Sorted distinct node ids (byte order) from several arrays."""
    if not symbol_chunks:
        return pa.array([], pa.string())
    merged = pc.unique(pa.chunked_array(symbol_chunks, type=pa.string()))
    vocab = pc.take(merged, pc.sort_indices(merged))
    vocab = vocab.combine_chunks() if isinstance(vocab, pa.ChunkedArray) else vocab
    if pc.all(pc.string_is_ascii(vocab)).as_py() is False:
        raise ValueError("non-ASCII node id; byte order would differ from code-point order")
    return vocab


# --------------------------------------------------------------------------- incidence

def dedup_incidence(patent_rank: np.ndarray, node_index: np.ndarray, n_nodes: int):
    """Sorted, de-duplicated (patent_rank, node_index) pairs plus duplicate count."""
    combined = patent_rank.astype(np.int64) * np.int64(n_nodes) + node_index.astype(np.int64)
    unique = np.unique(combined)
    p = (unique // n_nodes).astype(np.int32)
    n = (unique % n_nodes).astype(np.int32)
    return p, n, int(combined.size - unique.size)


def patent_groups(patent_rank_sorted: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Start offsets and sizes of consecutive equal patent ranks."""
    if patent_rank_sorted.size == 0:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    change = np.flatnonzero(np.diff(patent_rank_sorted)) + 1
    starts = np.concatenate(([0], change)).astype(np.int64)
    sizes = np.diff(np.concatenate((starts, [patent_rank_sorted.size]))).astype(np.int64)
    return starts, sizes


def pair_keys(starts: np.ndarray, sizes: np.ndarray, nodes: np.ndarray, n_nodes: int) -> np.ndarray:
    """All within-patent unordered pairs as int64 keys (u < v because nodes are sorted per patent)."""
    out: list[np.ndarray] = []
    for s in np.unique(sizes[sizes >= 2]):
        s = int(s)
        sel = starts[sizes == s]
        iu, ju = np.triu_indices(s, 1)
        rows_per_block = max(1, PAIR_BLOCK // len(iu))
        for lo in range(0, sel.size, rows_per_block):
            block = nodes[sel[lo:lo + rows_per_block, None] + np.arange(s)]
            u = block[:, iu].astype(np.int64)
            v = block[:, ju].astype(np.int64)
            if np.any(u >= v):
                raise AssertionError("nodes not strictly increasing within patent")
            out.append((u * n_nodes + v).ravel())
    if not out:
        return np.zeros(0, np.int64)
    return np.concatenate(out)


def unique_counts(keys: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Sorted unique keys and int64 multiplicities."""
    if keys.size == 0:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    k, c = np.unique(keys, return_counts=True)
    return k, c.astype(np.int64)


def merge_partitions(parts: Sequence[tuple[np.ndarray, np.ndarray]], n_partitions: int) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """Merge several sorted (key, count) runs into globally sorted unique (key, summed count) chunks.

    Each output chunk covers a disjoint key range [lo, hi), so concatenating the chunks gives the
    full sorted edge list while only one range is materialised at a time.
    """
    parts = [(k, c) for k, c in parts if k.size]
    if not parts:
        return
    largest = max(parts, key=lambda kc: kc[0].size)[0]
    n_partitions = max(1, min(n_partitions, largest.size))
    cuts = np.unique(largest[(np.arange(1, n_partitions) * largest.size) // n_partitions]) if n_partitions > 1 else np.zeros(0, np.int64)
    bounds = [None, *cuts.tolist(), None]
    for lo, hi in zip(bounds[:-1], bounds[1:]):
        ks, cs = [], []
        for k, c in parts:
            a = 0 if lo is None else int(np.searchsorted(k, lo, "left"))
            b = k.size if hi is None else int(np.searchsorted(k, hi, "left"))
            if b > a:
                ks.append(k[a:b]); cs.append(c[a:b])
        if not ks:
            continue
        if len(ks) == 1:
            yield ks[0], cs[0].astype(np.int64)
            continue
        kk = np.concatenate(ks); cc = np.concatenate(cs).astype(np.int64)
        order = np.argsort(kk, kind="stable")
        kk = kk[order]; cc = cc[order]
        starts = np.concatenate(([0], np.flatnonzero(np.diff(kk)) + 1))
        yield kk[starts], np.add.reduceat(cc, starts).astype(np.int64)


def split_keys(keys: np.ndarray, n_nodes: int) -> tuple[np.ndarray, np.ndarray]:
    return (keys // n_nodes).astype(np.int32), (keys % n_nodes).astype(np.int32)


# --------------------------------------------------------------------------- canonical content

class CanonicalTSV:
    """sha256 of rows as UTF-8 TSV: header line of column names, then one line per row,
    '\\t' separated, '\\n' terminated, integers in decimal, strings verbatim, floats repr()."""

    def __init__(self, columns: Sequence[str]):
        self.columns = list(columns)
        self._h = hashlib.sha256(("\t".join(self.columns) + "\n").encode("utf-8"))
        self.rows = 0

    def update(self, arrays: Sequence) -> None:
        arrays = [a if isinstance(a, (pa.Array, pa.ChunkedArray)) else pa.array(a) for a in arrays]
        if len(arrays) != len(self.columns):
            raise ValueError("column count mismatch")
        n = len(arrays[0])
        for lo in range(0, n, TSV_CHUNK):
            self._update_chunk([a.slice(lo, TSV_CHUNK) for a in arrays])

    def _update_chunk(self, arrays) -> None:
        cols = []
        for a in arrays:
            if isinstance(a, pa.ChunkedArray):
                a = a.combine_chunks()
            if a.null_count:
                raise ValueError("nulls are not allowed in canonical content")
            if pa.types.is_floating(a.type):
                a = pa.array([repr(float(x)) for x in a.to_numpy()], pa.string())
            elif pa.types.is_string(a.type) or pa.types.is_large_string(a.type):
                if pc.any(pc.match_substring_regex(a, "[\t\n\r]")).as_py():
                    raise ValueError("tab/newline in string column")
                a = a.cast(pa.string())
            else:
                a = pc.cast(a, pa.string())
            cols.append(a)
        line = pc.binary_join_element_wise(*cols, "\t") if len(cols) > 1 else cols[0]
        line = pc.binary_join_element_wise(line, pa.scalar(""), "\n")
        if isinstance(line, pa.ChunkedArray):
            line = line.combine_chunks()
        if len(line) == 0:
            return
        offsets = np.frombuffer(line.buffers()[1], dtype=np.int32, count=len(line) + 1, offset=line.offset * 4)
        self._h.update(memoryview(line.buffers()[2])[int(offsets[0]):int(offsets[-1])])
        self.rows += len(line)

    def hexdigest(self) -> str:
        return self._h.hexdigest()


def reference_tsv_sha256(columns: Sequence[str], rows: Iterable[Sequence]) -> str:
    """Slow pure-Python reference of CanonicalTSV (tests only)."""
    h = hashlib.sha256(("\t".join(columns) + "\n").encode("utf-8"))
    for row in rows:
        h.update(("\t".join(repr(float(x)) if isinstance(x, float) else str(x) for x in row) + "\n").encode("utf-8"))
    return h.hexdigest()


# --------------------------------------------------------------------------- node statistics

class EdgeAccumulator:
    """Streams edge chunks; accumulates degree, strength and structural QA flags."""

    def __init__(self, n_nodes: int):
        self.n = n_nodes
        self.degree = np.zeros(n_nodes, np.int64)
        self.strength = np.zeros(n_nodes, np.int64)
        self.edges = 0
        self.weight_total = 0
        self.last_key = -1
        self.no_self_loops = True
        self.u_lt_v = True
        self.sorted_unique = True
        self.min_count = None

    def add(self, keys: np.ndarray, counts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        u, v = split_keys(keys, self.n)
        if keys.size:
            self.sorted_unique &= bool(keys[0] > self.last_key and np.all(np.diff(keys) > 0))
            self.last_key = int(keys[-1])
            self.no_self_loops &= bool(np.all(u != v))
            self.u_lt_v &= bool(np.all(u < v))
            cmin = int(counts.min())
            self.min_count = cmin if self.min_count is None else min(self.min_count, cmin)
            self.degree += np.bincount(u, minlength=self.n) + np.bincount(v, minlength=self.n)
            su = np.bincount(u, weights=counts, minlength=self.n)
            sv = np.bincount(v, weights=counts, minlength=self.n)
            self.strength += np.rint(su + sv).astype(np.int64)
            self.edges += int(keys.size)
            self.weight_total += int(counts.sum())
        return u, v


def sampled_recount(p_sorted: np.ndarray, n_sorted: np.ndarray, sample: np.ndarray):
    """Independent degree/strength for sampled nodes straight from incidence.

    p_sorted/n_sorted: de-duplicated incidence sorted by (patent_rank, node_index).
    Returns dict node -> (degree, strength) where strength = sum over the node's patents of (size-1).
    """
    starts, sizes = patent_groups(p_sorted)
    patent_ids = p_sorted[starts]
    out = {}
    for x in sample.tolist():
        rows = np.flatnonzero(n_sorted == x)
        pats = p_sorted[rows]
        gi = np.searchsorted(patent_ids, pats)
        lens = sizes[gi]
        strength = int((lens - 1).sum())
        if rows.size == 0:
            out[x] = (0, 0)
            continue
        idx = np.concatenate([np.arange(starts[g], starts[g] + sizes[g]) for g in gi])
        neigh = np.unique(n_sorted[idx])
        out[x] = (int(neigh.size - 1), strength)
    return out
