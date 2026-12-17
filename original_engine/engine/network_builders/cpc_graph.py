"""Chunked CPC layer construction: per-year pair lists merged by key range, int32 node ids.

`build_layer` takes already-verified per-year incidence tables (patent_id, entity_id) through a
loader callback so that tests can feed synthetic data and production can feed verified parquet.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from cpc_core import (CanonicalTSV, EdgeAccumulator, dedup_incidence, merge_partitions, pair_keys,
                      patent_groups, sorted_vocabulary, subclass_symbols, unique_counts)

NODE_COLS = ["node_index", "node_id", "membership_count", "degree", "strength_count"]
EDGE_COLS = ["u", "v", "shared_patent_count"]
INC_COLS = ["patent_id", "node_index"]
NODE_SCHEMA = pa.schema([("node_index", pa.int32()), ("node_id", pa.string()), ("membership_count", pa.int64()),
                         ("degree", pa.int32()), ("strength_count", pa.int64())])
EDGE_SCHEMA = pa.schema([("u", pa.int32()), ("v", pa.int32()), ("shared_patent_count", pa.int64())])
INC_SCHEMA = pa.schema([("patent_id", pa.string()), ("node_index", pa.int32())])
SCHEMAS = {"NODES.parquet": (NODE_SCHEMA, NODE_COLS), "EDGES.parquet": (EDGE_SCHEMA, EDGE_COLS),
           "INCIDENCE.parquet": (INC_SCHEMA, INC_COLS)}
ROW_GROUP = 4_000_000

Loader = Callable[[int], pa.Table]   # year -> table(patent_id: string, entity_id: string)


@dataclass
class BuildResult:
    outputs: dict = field(default_factory=dict)      # file name -> {path, rows, canonical_content_sha256}
    counts: dict = field(default_factory=dict)
    stats: dict = field(default_factory=dict)
    flags: dict = field(default_factory=dict)
    degree: np.ndarray | None = None
    strength: np.ndarray | None = None
    membership: np.ndarray | None = None
    p_sorted: np.ndarray | None = None
    n_sorted: np.ndarray | None = None


def _year_symbols(table: pa.Table, cohort_ids: pa.Array, subclass: bool):
    rank = pc.index_in(table["patent_id"], value_set=cohort_ids)
    rank = rank.combine_chunks() if isinstance(rank, pa.ChunkedArray) else rank
    keep = pc.is_valid(rank)
    dropped = len(rank) - int(pc.sum(keep).as_py() or 0)
    sym = pc.filter(table["entity_id"], keep)
    sym = sym.combine_chunks() if isinstance(sym, pa.ChunkedArray) else sym
    if pc.all(pc.string_is_ascii(sym)).as_py() is False:
        raise ValueError("non-ASCII CPC symbol")
    if subclass:
        sym = subclass_symbols(sym)
    return pc.filter(rank, keep).to_numpy(zero_copy_only=False).astype(np.int32), sym, dropped


def _collect(years: Sequence[int], loader: Loader, cohort_ids: pa.Array, subclass: bool):
    """Pass 1: window vocabulary. Pass 2 (generator): per-year deduped (p, n)."""
    uniq, raw_rows, dropped = [], 0, 0
    for y in years:
        t = loader(y)
        _, sym, d = _year_symbols(t, cohort_ids, subclass)
        raw_rows += t.num_rows
        dropped += d
        uniq.append(pc.unique(sym))
    vocab = sorted_vocabulary(uniq)
    return vocab, raw_rows, dropped


def _year_pn(y: int, loader: Loader, cohort_ids: pa.Array, subclass: bool, vocab: pa.Array):
    rank, sym, _ = _year_symbols(loader(y), cohort_ids, subclass)
    nidx = pc.index_in(sym, value_set=vocab)
    if nidx.null_count:
        raise AssertionError("symbol missing from window vocabulary")
    nidx = nidx.to_numpy(zero_copy_only=False).astype(np.int32)
    return dedup_incidence(rank, nidx, max(len(vocab), 1))


def _write_nodes(out_dir: Path, vocab: pa.Array, membership, degree, strength) -> dict:
    n = len(vocab)
    if degree.size and degree.max() > np.iinfo(np.int32).max:
        raise OverflowError("degree exceeds int32")
    cols = [pa.array(np.arange(n, dtype=np.int32)), vocab, pa.array(membership.astype(np.int64)),
            pa.array(degree.astype(np.int32)), pa.array(strength.astype(np.int64))]
    table = pa.Table.from_arrays(cols, schema=NODE_SCHEMA)
    path = out_dir / "NODES.parquet"
    pq.write_table(table, path, compression="zstd")
    h = CanonicalTSV(NODE_COLS)
    h.update(cols)
    return {"path": str(path), "rows": n, "canonical_content_sha256": h.hexdigest()}


def build_layer(layer: str, years: Sequence[int], loader: Loader, cohort_ids: pa.Array, out_dir: Path,
                n_partitions: int = 16, keep_incidence: bool = True) -> BuildResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    subclass = layer == "CPC_subclass_projection"
    projection = layer != "CPC_patent_incidence"
    vocab, raw_rows, dropped = _collect(years, loader, cohort_ids, subclass)
    n_nodes = len(vocab)
    res = BuildResult()
    membership = np.zeros(n_nodes, np.int64)
    parts, ps, ns = [], [], []
    dup_rows = contributions = patents_with_inc = 0
    for y in years:
        p, n, dups = _year_pn(y, loader, cohort_ids, subclass, vocab)
        dup_rows += dups
        membership += np.bincount(n, minlength=n_nodes)
        starts, sizes = patent_groups(p)
        patents_with_inc += int(starts.size)
        if projection:
            contributions += int((sizes * (sizes - 1) // 2).sum())
            k, c = unique_counts(pair_keys(starts, sizes, n, n_nodes))
            parts.append((k, c.astype(np.int32)))  # per-year multiplicity <= patents in a year
        ps.append(p); ns.append(n)
    keys = np.concatenate([p.astype(np.int64) * max(n_nodes, 1) + n for p, n in zip(ps, ns)]) if ps else np.zeros(0, np.int64)
    del ps, ns
    keys.sort()
    if keys.size and np.any(np.diff(keys) == 0):
        raise AssertionError("patent appears in more than one year partition")
    p_all = (keys // max(n_nodes, 1)).astype(np.int32)
    n_all = (keys % max(n_nodes, 1)).astype(np.int32)
    del keys
    res.stats = {"raw_incidence_rows": raw_rows, "out_of_cohort_rows_dropped": dropped,
                 "duplicate_or_collapsed_patent_node_rows": dup_rows, "dedup_incidence_rows": int(p_all.size),
                 "patents_with_incidence": patents_with_inc, "n_partitions": n_partitions}
    if projection:
        acc = _write_edges(out_dir, parts, n_nodes, n_partitions, res)
        del parts
        degree, strength = acc.degree, acc.strength
        res.stats["pair_contributions_sum_C(s,2)"] = contributions
        res.stats["edge_weight_total"] = acc.weight_total
        res.flags = {"no_self_loops": acc.no_self_loops, "u_lt_v": acc.u_lt_v, "sorted_unique": acc.sorted_unique,
                     "min_shared_patent_count_ge_1": (acc.min_count or 1) >= 1,
                     "pair_weight_conservation": acc.weight_total == contributions}
        res.counts = {"node_count": n_nodes, "edge_count": acc.edges, "isolate_count": int((degree == 0).sum()),
                      "max_degree": int(degree.max()) if n_nodes else 0, "arc_count": None, "incidence_rows": None}
    else:
        _write_incidence(out_dir, p_all, n_all, cohort_ids, res)
        degree = membership.copy()
        strength = np.zeros(n_nodes, np.int64)
        res.counts = {"node_count": n_nodes, "edge_count": int(p_all.size), "isolate_count": int((degree == 0).sum()),
                      "max_degree": int(degree.max()) if n_nodes else 0, "arc_count": None, "incidence_rows": int(p_all.size)}
    res.outputs["NODES.parquet"] = _write_nodes(out_dir, vocab, membership, degree, strength)
    res.degree, res.strength, res.membership = degree, strength, membership
    if keep_incidence:
        res.p_sorted, res.n_sorted = p_all, n_all
    return res


def _write_edges(out_dir: Path, parts, n_nodes: int, n_partitions: int, res: BuildResult) -> EdgeAccumulator:
    path = out_dir / "EDGES.parquet"
    acc = EdgeAccumulator(n_nodes)
    h = CanonicalTSV(EDGE_COLS)
    with pq.ParquetWriter(path, EDGE_SCHEMA, compression="zstd") as w:
        for k, c in merge_partitions(parts, n_partitions):
            u, v = acc.add(k, c)
            cols = [pa.array(u), pa.array(v), pa.array(c.astype(np.int64))]
            h.update(cols)
            w.write_table(pa.Table.from_arrays(cols, schema=EDGE_SCHEMA), row_group_size=ROW_GROUP)
    res.outputs["EDGES.parquet"] = {"path": str(path), "rows": acc.edges, "canonical_content_sha256": h.hexdigest()}
    return acc


def _write_incidence(out_dir: Path, p_all: np.ndarray, n_all: np.ndarray, cohort_ids: pa.Array, res: BuildResult) -> None:
    path = out_dir / "INCIDENCE.parquet"
    h = CanonicalTSV(INC_COLS)
    with pq.ParquetWriter(path, INC_SCHEMA, compression="zstd") as w:
        for lo in range(0, max(p_all.size, 1), ROW_GROUP):
            p = p_all[lo:lo + ROW_GROUP]
            if p.size == 0:
                break
            cols = [pc.take(cohort_ids, pa.array(p)), pa.array(n_all[lo:lo + ROW_GROUP])]
            h.update(cols)
            w.write_table(pa.Table.from_arrays(cols, schema=INC_SCHEMA))
    res.outputs["INCIDENCE.parquet"] = {"path": str(path), "rows": int(p_all.size), "canonical_content_sha256": h.hexdigest()}


def read_back(path: Path) -> tuple[str, int]:
    """Canonical hash recomputed from the written parquet file; schema must match exactly."""
    schema, cols = SCHEMAS[Path(path).name]
    h = CanonicalTSV(cols)
    with pq.ParquetFile(path) as pf:
        if not pf.schema_arrow.equals(schema):
            raise AssertionError(f"schema mismatch in {path}: {pf.schema_arrow}")
        for batch in pf.iter_batches(batch_size=2_000_000):
            h.update([batch.column(i) for i in range(len(cols))])
    return h.hexdigest(), h.rows
