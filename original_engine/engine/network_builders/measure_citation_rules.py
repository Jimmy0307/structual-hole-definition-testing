"""Measure node/arc counts of the candidate citation window rules (NO receipt, NO graph files).

The citation window boundary is not frozen (see CITATION_WINDOW_DECISION_MEMO.md), so
this script only measures: one streaming pass over g_us_patent_citation.tsv.zip keeping
rows whose citing patent is in the pooled ALL_UTILITY cohort, then counts per candidate
rule for year_2016 and pooled_2016_2025. Direction is always citing -> cited.

Usage: python -B measure_citation_rules.py
"""
from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

sys.path.insert(0, str(Path(__file__).resolve().parent))
import netcommon as nc  # noqa: E402

CITATION_ZIP = Path(r"C:\NTUST_PAPER\data\patentsview_20261120\g_us_patent_citation.tsv.zip")
CITATION_SHA = "2f47e929065ba42f6e28fd089e776c6bd8847162ef5e79afd2ae39af3222a2f5"
GRANT_INDEX = nc.REV / "data_index" / "GRANT_INDEX.parquet"
GRANT_INDEX_SHA = "40b7cb18c5fab88acc23adbef487d55576266552033050bad124835b6cb51ed7"
OUT = nc.NETWORKS / "citation_rule_measurement" / "CITATION_RULE_MEASUREMENTS.json"
NONDIGIT_BASE = 10 ** 10
NO_DATE = np.iinfo(np.int32).min


class KeyCoder:
    """Injective int64 key for patent-id strings: digits -> int value; others -> 1e10 + dictionary code."""

    def __init__(self) -> None:
        self.codes: dict[str, int] = {}

    def encode(self, arr: pa.Array) -> np.ndarray:
        arr = arr.cast(pa.string())
        is_digit = pc.and_(pc.utf8_is_digit(arr), pc.less_equal(pc.utf8_length(arr), 12))
        is_digit = is_digit.fill_null(False)
        keys = np.full(len(arr), -1, dtype=np.int64)
        dmask = is_digit.to_numpy(zero_copy_only=False)
        if dmask.any():
            keys[dmask] = pc.cast(arr.filter(is_digit), pa.int64()).to_numpy(zero_copy_only=False)
        other = np.flatnonzero(~dmask)
        if len(other):
            vals = arr.take(pa.array(other)).to_pylist()
            for pos, s in zip(other, vals):
                if s:  # blank stays -1
                    code = self.codes.get(s)
                    if code is None:
                        code = NONDIGIT_BASE + len(self.codes)
                        self.codes[s] = code
                    keys[pos] = code
        return keys


def load_grant_index(coder: KeyCoder):
    t = pq.read_table(GRANT_INDEX, columns=["patent_id", "patent_date"])
    keys = coder.encode(t["patent_id"].combine_chunks())
    dates = pc.cast(pc.strptime(t["patent_date"].combine_chunks().cast(pa.string()), format="%Y-%m-%d", unit="s",
                                error_is_null=True), pa.date32())
    days = dates.cast(pa.int32()).fill_null(NO_DATE).to_numpy(zero_copy_only=False).astype(np.int32)
    order = np.argsort(keys, kind="stable")
    if len(np.unique(keys)) != len(keys):
        raise RuntimeError("grant index keys not unique")
    return keys[order], days[order]


def load_cohort():
    by_year = nc.load_cohort_ids_by_year()
    ids, years = [], []
    for y, lst in by_year.items():
        ids.extend(lst)
        years.extend([y] * len(lst))
    keys = np.array([int(p) for p in ids], dtype=np.int64)  # cohort ids are all digit strings (checked by int())
    yrs = np.array(years, dtype=np.int16)
    order = np.argsort(keys)
    return keys[order], yrs[order], by_year


def lookup(sorted_keys: np.ndarray, q: np.ndarray) -> np.ndarray:
    pos = np.searchsorted(sorted_keys, q)
    pos_c = np.minimum(pos, len(sorted_keys) - 1)
    found = sorted_keys[pos_c] == q
    return np.where(found, pos_c, -1)


def scan(coder: KeyCoder, cohort_keys: np.ndarray):
    citing_parts, cited_parts = [], []
    raw_rows = 0
    with zipfile.ZipFile(CITATION_ZIP) as zf:
        member = next(n for n in zf.namelist() if n.endswith(".tsv"))
        with zf.open(member) as stream:
            reader = pacsv.open_csv(
                stream,
                read_options=pacsv.ReadOptions(block_size=64 << 20, use_threads=True),
                parse_options=pacsv.ParseOptions(delimiter="\t", newlines_in_values=True),
                convert_options=pacsv.ConvertOptions(include_columns=["patent_id", "citation_patent_id"],
                                                     column_types={"patent_id": pa.string(), "citation_patent_id": pa.string()},
                                                     null_values=[], strings_can_be_null=False))
            for batch in reader:
                raw_rows += batch.num_rows
                citing = batch.column("patent_id")
                dmask = pc.utf8_is_digit(citing).fill_null(False)
                ck = np.full(batch.num_rows, -1, dtype=np.int64)
                dm = dmask.to_numpy(zero_copy_only=False)
                if dm.any():
                    ck[dm] = pc.cast(citing.filter(dmask), pa.int64()).to_numpy(zero_copy_only=False)
                sel = lookup(cohort_keys, ck) >= 0
                if not sel.any():
                    continue
                idx = np.flatnonzero(sel)
                citing_parts.append(ck[idx])
                cited_parts.append(coder.encode(batch.column("citation_patent_id").take(pa.array(idx))))
    return np.concatenate(citing_parts), np.concatenate(cited_parts), raw_rows


def count_variant(pairs: np.ndarray, self_row: np.ndarray, ted_c: np.ndarray, cit_pos: np.ndarray,
                  ted_keys_sorted: np.ndarray, c_keys: np.ndarray, base_nodes: np.ndarray, internal: bool) -> dict:
    """pairs/self_row/ted_c/cit_pos are already restricted to the variant's rows."""
    n_rows = len(pairs)
    uniq = np.unique(pairs)
    self_loops = int(len(np.unique(pairs[self_row]))) if n_rows else 0
    targets = ted_keys_sorted[np.unique(ted_c)] if n_rows else np.empty(0, dtype=np.int64)
    citers = c_keys[np.unique(cit_pos)] if n_rows else np.empty(0, dtype=np.int64)
    nodes = len(base_nodes) if internal else len(np.union1d(base_nodes, targets))
    active = len(np.union1d(citers, targets))
    return {"raw_rows": int(n_rows), "unique_arcs_incl_self_loops": int(len(uniq)), "self_loop_arcs": self_loops,
            "unique_arcs_excl_self_loops": int(len(uniq) - self_loops),
            "duplicate_ordered_rows": int(n_rows - len(uniq)), "node_count": int(nodes),
            "non_isolate_nodes": int(active), "isolate_nodes": int(nodes - active)}


def main() -> int:
    t0 = time.perf_counter()
    est = 0
    ok, free = nc.disk_preflight(est)
    if not ok:
        raise SystemExit("BLOCKED_RESOURCE:DISK_RESERVE_12GB")
    inputs = {"citation_zip": {"path": str(CITATION_ZIP), "recorded_sha256": CITATION_SHA,
                               "bytes": CITATION_ZIP.stat().st_size, "rehashed_sha256": nc.sha256_file(CITATION_ZIP)},
              "grant_index": {"path": str(GRANT_INDEX), "recorded_sha256": GRANT_INDEX_SHA,
                              "rehashed_sha256": nc.sha256_file(GRANT_INDEX)}}
    for v in inputs.values():
        if v["rehashed_sha256"] != v["recorded_sha256"]:
            raise SystemExit(f"INPUT_SHA_MISMATCH {v['path']}")
    coder = KeyCoder()
    g_keys, g_days = load_grant_index(coder)
    c_keys, c_years, by_year = load_cohort()
    fps = nc.load_cohort_fingerprints()
    cohort_checks = {}
    for w in ("year_2016", "pooled_2016_2025"):
        ids = nc.window_cohort(by_year, nc.WINDOWS[w])
        cohort_checks[w] = nc.verify_window_cohort(w, ids, fps)
        if not cohort_checks[w]["match"]:
            raise SystemExit("COHORT_FINGERPRINT_MISMATCH")
    del by_year
    t_scan = time.perf_counter()
    cit, ted, raw_rows = scan(coder, c_keys)
    scan_s = time.perf_counter() - t_scan
    blank = ted == -1
    self_row_all = cit == ted
    cit_pos = lookup(c_keys, cit).astype(np.int32)
    cit_year = c_years[cit_pos]
    cit_day = g_days[lookup(g_keys, cit)]
    tpos = lookup(g_keys, ted)
    unindexed = tpos < 0
    ted_day = np.where(unindexed, NO_DATE, g_days[np.maximum(tpos, 0)]).astype(np.int32)
    del tpos
    lag_known = (~unindexed) & (ted_day != NO_DATE) & (cit_day != NO_DATE)
    neg = lag_known & (cit_day.astype(np.int64) < ted_day.astype(np.int64))
    del cit_day, ted_day
    cpos = lookup(c_keys, ted)
    ted_year = np.where(cpos >= 0, c_years[np.maximum(cpos, 0)], -1).astype(np.int16)
    del cpos
    ted_keys_sorted, ted_c = np.unique(ted, return_inverse=True)
    ted_c = ted_c.astype(np.int64)
    pairs_all = (cit_pos.astype(np.int64) << 32) | ted_c
    del cit, ted

    results = {}
    for w in ("year_2016", "pooled_2016_2025"):
        yrs = np.array(nc.WINDOWS[w], dtype=np.int16)
        in_w = np.isin(cit_year, yrs) & ~blank
        tgt_in_w = np.isin(ted_year, yrs)
        base = c_keys[np.isin(c_years, yrs)]
        variants = {
            "raw": None,
            "exclude_negative_keep_unknown": ~neg,
            "known_nonnegative_only": lag_known & ~neg,
        }
        wres = {"citing_rows_in_window_nonblank_target": int(in_w.sum()),
                "blank_target_rows": int((np.isin(cit_year, yrs) & blank).sum()),
                "target_unindexed_rows": int((in_w & unindexed).sum()),
                "negative_lag_rows": int((in_w & neg).sum()),
                "internal_rows_negative_lag": int((in_w & tgt_in_w & neg).sum()),
                "cohort_nodes": int(len(base))}
        for rule, internal in (("R1_internal_window_both_endpoints_in_window_cohort", True),
                               ("R2_historical_targets_citing_in_window_any_target", False)):
            for vname, vmask in variants.items():
                m = in_w & tgt_in_w if internal else in_w.copy()
                if vmask is not None:
                    m &= vmask
                idx = np.flatnonzero(m)
                del m
                wres[f"{rule}|{vname}"] = count_variant(pairs_all[idx], self_row_all[idx], ted_c[idx], cit_pos[idx],
                                                        ted_keys_sorted, c_keys, base, internal)
                del idx
        results[w] = wres
        print(w, json.dumps({k: v for k, v in wres.items() if "|raw" in k}), flush=True)
    n_selected = len(pairs_all)
    out = {"schema": "shb-citation-rule-measurement/1", "status": "MEASUREMENT_ONLY_NO_RECEIPT",
           "direction": "citing patent -> cited patent (row patent_id -> citation_patent_id)",
           "inputs": inputs, "cohort_checks": cohort_checks, "raw_rows_scanned": int(raw_rows),
           "selected_rows_citing_in_pooled_cohort": int(n_selected),
           "non_digit_id_codes": len(coder.codes), "results": results,
           "notes": ["node_count for R1 = full window ALL_UTILITY cohort (isolates retained, as 2016 pilot INTERNAL_2016)",
                     "node_count for R2 = window cohort union every nonblank cited id (as 2016 pilot HISTORICAL_TARGETS)",
                     "unique arcs = distinct ordered (citing, cited) pairs; duplicate_ordered_rows = raw rows - unique arcs",
                     "lag = citing grant date - cited grant date (GRANT_INDEX); negative = cited granted after citing"],
           "resources": {"peak_rss_bytes": nc.peak_rss_bytes(), "wall_seconds": round(time.perf_counter() - t0, 1),
                         "scan_seconds": round(scan_s, 1), "free_disk_bytes_before": free, "disk_bytes_written": None},
           "measured_utc": nc.utc_now()}
    nc.atomic_write_text(OUT, json.dumps(out, indent=1) + "\n")
    out["resources"]["disk_bytes_written"] = OUT.stat().st_size
    nc.atomic_write_text(OUT, json.dumps(out, indent=1) + "\n")
    print(json.dumps({w: {k: v for k, v in r.items() if "|raw" in k} for w, r in results.items()}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
