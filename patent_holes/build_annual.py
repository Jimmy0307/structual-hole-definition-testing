"""Step 1 (optional): PatentsView raw files -> small annual tables that every later step uses.

Cohort: every US utility patent granted 2016-2025 that is not withdrawn. No sampling.
Technology tie: one patent carries both CPC subclasses. Assignee tie: one patent lists both assignees.
"""
from __future__ import annotations

import hashlib
import logging
import zipfile
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
from pyarrow import csv

from .config import ANNUAL, RAW, RAW_FILES, YEARS

LOG = logging.getLogger(__name__)
SUBCLASS = r"^[A-HY][0-9][0-9][A-Z]"


def read_batches(path: Path, columns: list[str]) -> Iterator[pa.RecordBatch]:
    """Stream selected columns of a zipped TSV as strings."""
    with zipfile.ZipFile(path) as archive, archive.open(archive.namelist()[0]) as stream:
        yield from csv.open_csv(
            stream,
            read_options=csv.ReadOptions(block_size=16 << 20),
            parse_options=csv.ParseOptions(delimiter="\t", newlines_in_values=True),
            convert_options=csv.ConvertOptions(include_columns=columns, column_types=dict.fromkeys(columns, pa.string())))


def cohort_digest(sorted_ids: list[str]) -> str:
    """SHA-256 over (8-byte length, id) in sorted order; same digest as the original study's fingerprints."""
    digest = hashlib.sha256()
    for item in sorted_ids:
        raw = item.encode("ascii")
        digest.update(len(raw).to_bytes(8, "big") + raw)
    return digest.hexdigest()


def load_cohort(raw: Path) -> pd.Series:
    """Grant year indexed by patent id."""
    parts = []
    for batch in read_batches(raw / RAW_FILES[0], ["patent_id", "patent_type", "patent_date", "withdrawn"]):
        d = batch.to_pandas()
        year = d.patent_date.str[:4]
        keep = (d.patent_type == "utility") & (d.withdrawn == "0") & year.isin([str(y) for y in YEARS])
        parts.append(pd.Series(year[keep].astype(np.int16).values, index=d.patent_id[keep].values))
    cohort = pd.concat(parts)
    if cohort.index.has_duplicates:
        raise ValueError("duplicate patent ids in g_patent")
    return cohort.sort_index()


def memberships(path: Path, column: str, cohort: pd.Series, subclass: bool) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Unique (patent position, entity position) pairs and the sorted entity ids."""
    ids = pa.array(cohort.index.values, pa.string())
    patents, entities = [], []
    for batch in read_batches(path, ["patent_id", column]):
        position = pc.index_in(batch.column("patent_id"), value_set=ids)
        entity = batch.column(column)
        keep = pc.and_(pc.is_valid(position), pc.fill_null(pc.not_equal(entity, ""), False))
        entity = pc.filter(entity, keep)
        if subclass:
            if pc.all(pc.match_substring_regex(entity, SUBCLASS)).as_py() is False:
                raise ValueError("unexpected CPC symbol")
            entity = pc.utf8_slice_codeunits(entity, 0, 4)
        patents.append(pc.filter(position, keep).to_numpy(zero_copy_only=False))
        entities.append(entity)
    codes = pa.chunked_array(entities).combine_chunks().dictionary_encode()
    names = np.array(codes.dictionary.to_pylist(), dtype=object)
    order = np.argsort(names)
    rank = np.empty(len(names), np.int64)
    rank[order] = np.arange(len(names))
    keys = np.unique(np.concatenate(patents).astype(np.int64) * len(names) + rank[codes.indices.to_numpy()])
    return keys // len(names), keys % len(names), names[order]


def pair_table(patent: np.ndarray, entity: np.ndarray, n: int) -> pd.DataFrame:
    """Every pair sharing a patent: number of shared patents and the fractional weight sum 1/(s-1)."""
    starts = np.flatnonzero(np.r_[True, np.diff(patent) > 0])
    sizes = np.diff(np.r_[starts, len(patent)])
    count, weight = np.zeros(n * n, np.int64), np.zeros(n * n)
    for s in np.unique(sizes[sizes > 1]):
        block = entity[starts[sizes == s][:, None] + np.arange(s)]
        u, v = np.triu_indices(s, 1)
        key = (block[:, u] * n + block[:, v]).ravel()
        here = np.bincount(key, minlength=n * n)
        count += here
        weight += here / (s - 1)
    hit = np.flatnonzero(count)
    return pd.DataFrame({"u": hit // n, "v": hit % n, "shared_patents": count[hit], "fractional_weight": weight[hit]})


def technology_tables(raw: Path, cohort: pd.Series) -> tuple[pd.DataFrame, pd.DataFrame]:
    patent, entity, names = memberships(raw / RAW_FILES[1], "cpc_group", cohort, subclass=True)
    year = cohort.values[patent]
    nodes, edges = [], []
    for y in YEARS:
        p, e = patent[year == y], entity[year == y]
        size = np.bincount(e, minlength=len(names))
        nodes.append(pd.DataFrame({"year": y, "node_id": names[size > 0], "patents": size[size > 0]}))
        table = pair_table(p, e, len(names))
        edges.append(table.assign(year=y, u=names[table.u], v=names[table.v]))
    return pd.concat(nodes, ignore_index=True), pd.concat(edges, ignore_index=True)[["year", "u", "v", "shared_patents", "fractional_weight"]]


def assignee_names(raw: Path, wanted: np.ndarray) -> pd.DataFrame:
    """Most frequent organisation name per assignee id. People are never named."""
    parts = []
    for batch in read_batches(raw / RAW_FILES[2], ["assignee_id", "disambig_assignee_organization"]):
        d = batch.to_pandas().rename(columns={"disambig_assignee_organization": "name"})
        parts.append(d[d.name.fillna("").ne("")].groupby(["assignee_id", "name"]).size())
    count = pd.concat(parts).groupby(level=[0, 1]).sum().rename("n").reset_index()
    best = count.sort_values(["assignee_id", "n", "name"], ascending=[True, False, True]).drop_duplicates("assignee_id")
    return best.set_index("assignee_id").name.reindex(wanted).fillna("(個人)").rename_axis("assignee_id").reset_index()


def build(raw: Path = RAW, out: Path = ANNUAL) -> dict[str, int]:
    """Create all annual tables from the three raw files."""
    missing = [f for f in RAW_FILES if not (raw / f).is_file()]
    if missing:
        raise FileNotFoundError(f"put these PatentsView files in {raw}: {missing}")
    out.mkdir(parents=True, exist_ok=True)
    cohort = load_cohort(raw)
    LOG.info("cohort: %s patents", f"{len(cohort):,}")
    rows = [(y, int((cohort == y).sum()), cohort_digest(list(cohort.index[cohort == y]))) for y in YEARS]
    pd.DataFrame(rows, columns=["year", "patents", "patent_id_sha256"]).to_csv(out / "cohort.csv", index=False, lineterminator="\n")
    nodes, edges = technology_tables(raw, cohort)
    nodes.to_parquet(out / "technology_nodes.parquet", compression="zstd", index=False)
    edges.to_parquet(out / "technology_edges.parquet", compression="zstd", index=False)
    LOG.info("technology: %s node-years, %s edge-years", len(nodes), len(edges))
    patent, entity, names = memberships(raw / RAW_FILES[2], "assignee_id", cohort, subclass=False)
    pd.DataFrame({"year": cohort.values[patent], "patent_id": cohort.index.values[patent].astype(np.int64).astype(np.int32),
                  "assignee": entity.astype(np.int32)}).to_parquet(out / "assignee_incidence.parquet", compression="zstd", index=False)
    table = assignee_names(raw, names)
    table.to_parquet(out / "assignee_names.parquet", compression="zstd", index=False)
    LOG.info("assignee: %s memberships, %s assignees", len(patent), len(names))
    return {"patents": len(cohort), "technology_edges": len(edges), "assignee_memberships": len(patent), "assignees": len(names)}
