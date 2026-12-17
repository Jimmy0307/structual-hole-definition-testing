"""Read-only build-cost estimator for unbuilt network layers (no graph is built).

Computes, per grant year 2016-2025, the quantities that drive projection size:
incidence rows, distinct entities, and the per-patent pair-contribution upper bound
sum_p s_p(s_p-1)/2 (an upper bound on unique projected edges; no dedup is done).
Citation: per (citing year, cited year) row counts for primary 2016-2025 grants,
so internal-window and historical-target edge counts can be summed per window.

Usage: python -B estimate_layer_build_cost.py <revision_dir> <raw_dir> <inventor_zip> <out_json>
Bounded: streams raw ZIP members in batches; never writes outside <out_json>.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys
import time
import zipfile
from collections import defaultdict

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

YEARS = list(range(2016, 2026))


def load_primary_index(revision: str) -> pd.Series:
    t = pq.read_table(os.path.join(revision, "data_index", "GRANT_INDEX.parquet"),
                      columns=["patent_id", "year", "primary"]).to_pandas()
    t = t[t["primary"]]
    return pd.Series(t["year"].astype(int).to_numpy(), index=pd.Index(t["patent_id"].to_numpy()))


def pair_sum(sizes: np.ndarray) -> int:
    s = sizes.astype(np.int64)
    return int((s * (s - 1) // 2).sum())


def cpc_years(revision: str) -> dict:
    out = {}
    pooled_sub, pooled_cls = set(), set()
    for y in YEARS:
        files = sorted(glob.glob(os.path.join(revision, "decade_data", "incidence", "CPC_CURRENT", f"year={y}", "bucket=*", "*.parquet")))
        df = pa.concat_tables([pq.read_table(f, columns=["patent_id", "entity_id"]) for f in files]).to_pandas()
        df["subclass"] = df["entity_id"].str.slice(0, 4)
        g_sizes = df.groupby("patent_id").size().to_numpy()
        sc = df[["patent_id", "subclass"]].drop_duplicates()
        s_sizes = sc.groupby("patent_id").size().to_numpy()
        subs, clss = set(df["entity_id"].unique()), set(sc["subclass"].unique())
        pooled_sub |= subs
        pooled_cls |= clss
        out[str(y)] = {
            "incidence_rows_group": int(len(df)), "entities_group": len(subs),
            "pair_upper_bound_group": pair_sum(g_sizes), "max_team_group": int(g_sizes.max()),
            "incidence_rows_subclass": int(len(sc)), "entities_subclass": len(clss),
            "pair_upper_bound_subclass": pair_sum(s_sizes), "parquet_bytes": int(sum(os.path.getsize(f) for f in files)),
        }
        del df, sc
    out["pooled_entities_group"] = len(pooled_sub)
    out["pooled_entities_subclass"] = len(pooled_cls)
    return out


def stream_zip(path: str, columns: list[str], block: int = 64 << 20):
    z = zipfile.ZipFile(path)
    member = z.open(z.namelist()[0])
    reader = pacsv.open_csv(member, read_options=pacsv.ReadOptions(block_size=block),
                            parse_options=pacsv.ParseOptions(delimiter="\t"),
                            convert_options=pacsv.ConvertOptions(include_columns=columns,
                                                                 column_types={c: pa.string() for c in columns}))
    for batch in reader:
        yield batch.to_pandas()


def inventor_years(zip_path: str, idx: pd.Series) -> dict:
    year_arr = idx.to_numpy()
    parts = []
    for df in stream_zip(zip_path, ["patent_id", "inventor_id"]):
        pos = idx.index.get_indexer(df["patent_id"].to_numpy())
        keep = pos >= 0
        sel = df.loc[keep, ["patent_id", "inventor_id"]].assign(year=year_arr[pos[keep]].astype(np.int16))
        parts.append(sel)
    inc = pd.concat(parts, ignore_index=True).drop_duplicates(["patent_id", "inventor_id"])
    del parts
    sizes = inc.groupby(["patent_id", "year"]).size().reset_index(name="s")
    inv_year = inc[["inventor_id", "year"]].drop_duplicates()
    out = {}
    for y in YEARS:
        s = sizes.loc[sizes["year"] == y, "s"].to_numpy()
        out[str(y)] = {"incidence_rows": int((inc["year"] == y).sum()), "pair_upper_bound": pair_sum(s),
                       "max_team": int(s.max()), "entities": int((inv_year["year"] == y).sum())}
    bit = (np.int64(1) << (inv_year["year"].to_numpy().astype(np.int64) - 2016))
    masks = pd.Series(bit).groupby(inv_year["inventor_id"].to_numpy()).sum().to_numpy()
    del inc
    out["window_entities"] = {}
    for label, years in windows():
        bits = sum(1 << (y - 2016) for y in years)
        out["window_entities"][label] = int(((masks & bits) != 0).sum())
    return out


def citation_years(raw_dir: str, idx: pd.Series) -> dict:
    zpath = os.path.join(raw_dir, "g_us_patent_citation.tsv.zip")
    mat = np.zeros((len(YEARS), len(YEARS)), dtype=np.int64)
    hist = np.zeros(len(YEARS), dtype=np.int64)
    year_arr = idx.to_numpy()
    for df in stream_zip(zpath, ["patent_id", "citation_patent_id"]):
        p = idx.index.get_indexer(df["patent_id"].to_numpy())
        k = p >= 0
        cy = year_arr[p[k]] - 2016
        hist += np.bincount(cy, minlength=len(YEARS))
        q = idx.index.get_indexer(df["citation_patent_id"].to_numpy()[k])
        kk = q >= 0
        np.add.at(mat, (cy[kk], year_arr[q[kk]] - 2016), 1)
    return {"citing_rows_by_year": {str(y): int(hist[i]) for i, y in enumerate(YEARS)},
            "citing_cited_primary_matrix": mat.tolist()}


def windows() -> list[tuple[str, list[int]]]:
    items = [(f"year_{y}", [y]) for y in YEARS]
    items.append(("pooled_2016_2025", YEARS))
    items += [(f"rolling3_{y}_{y + 2}", list(range(y, y + 3))) for y in range(2016, 2024)]
    items += [(f"rolling5_{y}_{y + 4}", list(range(y, y + 5))) for y in range(2016, 2022)]
    return items


def main(revision: str, raw_dir: str, inventor_zip: str, out_json: str) -> None:
    t0 = time.time()
    idx = load_primary_index(revision)
    result = {"schema": "shb-layer-build-cost-estimate/1", "primary_grants": int(len(idx)),
              "note": "pair_upper_bound = sum over patents of s(s-1)/2 before dedup; no graph built"}
    result["cpc_current"] = cpc_years(revision)
    print("cpc done", round(time.time() - t0), flush=True)
    result["inventor"] = inventor_years(inventor_zip, idx)
    print("inventor done", round(time.time() - t0), flush=True)
    result["citation"] = citation_years(raw_dir, idx)
    print("citation done", round(time.time() - t0), flush=True)
    result["elapsed_seconds"] = round(time.time() - t0, 1)
    with open(out_json, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
