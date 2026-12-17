"""Official raw 2016 citation replay; all writes are local to citation/.

Run: python run_citation.py [--stage all|extract|diagnostics] [--chunksize 250000]
Partitions preserve raw rows, including duplicates; graph diagnostics deduplicate
ordered source/target pairs and retain every eligible source as a node.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import gc
import hashlib
import json
import os
from pathlib import Path
import threading
import time
import zipfile

import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq
from scipy import sparse
from scipy.sparse.csgraph import connected_components

HERE = Path(__file__).resolve().parent
ROOT = Path(r'C:\NTUST_PAPER')
BENCHMARK = HERE.parent.parent
INDEX = HERE.parent / 'data_index' / 'GRANT_INDEX.parquet'
MANIFEST = BENCHMARK / 'work' / 'source_manifest.json'
LIMIT = 3_000_000_000
SENTINEL = np.iinfo(np.int32).min
PROCESS = psutil.Process()
PEAK = 0
START = time.time()


def atomic_json(path, obj):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding='utf-8')
    tmp.replace(path)


def memory():
    global PEAK
    info = PROCESS.memory_info()
    PEAK = max(PEAK, info.rss, getattr(info, 'peak_wset', 0))
    if PEAK > LIMIT:
        raise MemoryError(f'Process peak {PEAK} exceeds {LIMIT} byte cap')
    return int(PEAK)


def checkpoint(stage, **kwargs):
    obj = dict(stage=stage, updated_utc=datetime.now(timezone.utc).isoformat(),
               elapsed_seconds=round(time.time()-START, 3),
               peak_process_memory_bytes=memory())
    obj.update(kwargs)
    atomic_json(HERE / 'CHECKPOINT.json', obj)
    print(json.dumps(obj), flush=True)


def day_array(values):
    a = values if isinstance(values, (pa.Array, pa.ChunkedArray)) else pa.array(values)
    parsed = pc.strptime(a, format='%Y-%m-%d', unit='s', error_is_null=True)
    days = pc.cast(pc.cast(parsed, pa.date32()), pa.int32())
    return pc.fill_null(days, int(SENTINEL)).to_numpy(zero_copy_only=False).astype(np.int32)


def dates_output(days):
    return pa.array(days, mask=days == SENTINEL, type=pa.int32()).cast(pa.date32())


def find_ids(ids, sorted_ids):
    """Exact fixed-width UTF-8 search; no coercion/normalization of patent IDs."""
    ids = np.asarray(ids, dtype=sorted_ids.dtype)
    loc = np.searchsorted(sorted_ids, ids)
    safe = np.minimum(loc, len(sorted_ids)-1)
    valid = (loc < len(sorted_ids)) & (sorted_ids[safe] == ids)
    return safe, valid


def load_index():
    receipt_path = INDEX.with_name('GRANT_INDEX_RECEIPT.json')
    while True:
        try:
            receipt = json.loads(receipt_path.read_text())
            pf = pq.ParquetFile(INDEX)
            assert receipt['status'] == 'PASS_FULL_GRANT_TABLE_INDEX'
            assert receipt['duplicate_ids'] == 0
            assert pf.metadata.num_rows == receipt['rows']
            break
        except (FileNotFoundError, OSError, pa.ArrowInvalid):
            checkpoint('waiting_for_grant_index')
            time.sleep(3)
    t = pq.read_table(INDEX, use_threads=False)
    width = int(pc.max(pc.binary_length(t['patent_id'])).as_py())
    # Fixed bytes avoid a 9.45M-entry Python-object hash table.
    ids = np.asarray(t['patent_id'].to_numpy(), dtype=f'S{width}')
    order = np.argsort(ids, kind='stable')
    ids = ids[order]
    assert not np.any(ids[1:] == ids[:-1])
    days = day_array(t['patent_date'])[order]
    primary = t['primary'].to_numpy()[order]
    is2016 = t['is_2016'].to_numpy()[order]
    types_dict = pc.dictionary_encode(t['patent_type'].combine_chunks())
    types = types_dict.indices.to_numpy().astype(np.int8)[order]
    type_labels = types_dict.dictionary.to_pylist()
    withdrawn = np.asarray(t['withdrawn'].to_numpy(), dtype='S4')[order]
    universe = ids[is2016].copy()
    universe_days = days[is2016].copy()
    assert len(universe) == 303049, len(universe)
    del t, order, types_dict
    gc.collect()
    return dict(ids=ids, days=days, primary=primary, is2016=is2016,
                types=types, type_labels=type_labels, withdrawn=withdrawn,
                universe=universe, universe_days=universe_days, receipt=receipt)


def collect_counter(counter, series, prefix):
    for key, value in pd.Series(series).value_counts(dropna=False).items():
        counter[f'{prefix}::{key if key != "" else "(blank)"}'] += int(value)


def selected_chunks(stream, universe, chunksize):
    """Parse/filter in Arrow; materialize Python strings only for selected rows."""
    columns = ['patent_id','citation_sequence','citation_patent_id','citation_date',
               'record_name','wipo_kind','citation_category']
    values = pa.array(universe.astype(str))
    reader = pacsv.open_csv(stream,
        read_options=pacsv.ReadOptions(block_size=max(1 << 20, chunksize * 64), use_threads=False),
        parse_options=pacsv.ParseOptions(delimiter='\t', newlines_in_values=True),
        convert_options=pacsv.ConvertOptions(column_types={c: pa.string() for c in columns},
                      null_values=[], strings_can_be_null=False))
    for batch in reader:
        matches = pc.is_in(batch.column('patent_id'), value_set=values)
        offsets = np.flatnonzero(matches.to_numpy(zero_copy_only=False))
        yield len(batch), batch.filter(matches).to_pandas(), offsets


def extract(chunksize):
    if (HERE/'EXTRACTION_RECEIPT.json').exists():
        checkpoint('extraction_already_complete_using_receipt')
        return
    if (HERE/'edge_attributes').exists() and any((HERE/'edge_attributes').iterdir()):
        raise RuntimeError('Partial extraction present; preserve it and use a fresh run directory before rescanning')
    idx = load_index()
    records = json.loads(MANIFEST.read_text())['records']
    src = next(r for r in records if r['name'] == 'g_us_patent_citation.tsv.zip')
    grant_src = next(r for r in records if r['name'] == 'g_patent.tsv.zip')
    source = Path(src['local_path'])
    assert source.stat().st_size == src['bytes']
    assert src['status'] == 'HASHED' and src['sha256']
    pd.DataFrame({'patent_id': idx['universe'].astype(str),
                  'patent_date': dates_output(idx['universe_days']).to_pandas(),
                  'primary': True, 'is_2016': True}).to_parquet(HERE/'CITING_UNIVERSE.parquet', index=False)
    atomic_json(HERE/'SOURCE_RECEIPT.json', dict(
        manifest=str(MANIFEST), sources=[src, grant_src],
        hash_policy='Existing manifest SHA256 reused; citation compressed byte size checked, hash not recomputed',
        full_grant_index_receipt=idx['receipt'],
        source_release='UNKNOWN; 20261120 is a local directory label, not a verified data release',
        observation_date='UNKNOWN', current_disambiguation_temporal_leakage=True))
    out = HERE/'edge_attributes'
    out.mkdir(exist_ok=True)
    stats = Counter()
    boundary_counts = Counter()
    raw_total = selected = files = 0
    d2016 = int(np.datetime64('2016-01-01', 'D').astype('int64'))
    d2017 = int(np.datetime64('2017-01-01', 'D').astype('int64'))
    d1976 = int(np.datetime64('1976-01-01', 'D').astype('int64'))
    d2026 = int(np.datetime64('2026-01-01', 'D').astype('int64'))
    checkpoint('scan_started', raw_rows_scanned=0, selected_rows=0, expected_selected_rows=5624578,
               citing_universe=303049, source=str(source))
    with zipfile.ZipFile(source) as archive:
        member = next(n for n in archive.namelist() if n.endswith('.tsv'))
        with archive.open(member) as stream:
            last_checkpoint = time.time()
            for chunk_number, (chunk_length, frame, raw_positions) in enumerate(
                    selected_chunks(stream, idx['universe'], chunksize)):
                raw_row_numbers = raw_positions.astype(np.int64) + raw_total + 1
                raw_total += chunk_length
                if len(frame):
                    n = len(frame)
                    selected += n
                    pos, found = find_ids(frame['citation_patent_id'], idx['ids'])
                    spos, sfound = find_ids(frame['patent_id'], idx['universe'])
                    assert sfound.all()
                    sd = idx['universe_days'][spos]
                    td = idx['days'][pos].copy()
                    td[~found] = SENTINEL
                    cd = day_array(frame['citation_date'])
                    target_known = td != SENTINEL
                    source_known = sd != SENTINEL
                    lag_known = target_known & source_known
                    lag = sd.astype(np.int64) - td.astype(np.int64)
                    blank = frame['citation_patent_id'].eq('').to_numpy()
                    reason = np.full(n, 'known', dtype=object)
                    reason[~source_known] = 'citing_grant_date_missing_or_invalid'
                    reason[found & ~target_known] = 'target_grant_date_missing_or_invalid'
                    reason[~found] = 'target_not_in_full_grant_index_coverage_unknown'
                    reason[blank] = 'target_id_blank'
                    boundary = np.full(n, 'unindexed_unknown_coverage', dtype=object)
                    boundary[found & ~target_known] = 'indexed_date_missing_invalid'
                    boundary[target_known & (td < d2016)] = 'historical_before_2016_indexed'
                    boundary[target_known & (td >= d2017)] = 'future_after_2016_indexed'
                    boundary[target_known & (td >= d2016) & (td < d2017)] = 'target_2016_nonprimary'
                    internal = found & idx['is2016'][pos]
                    boundary[internal] = 'internal_2016_primary'
                    boundary[blank] = 'missing_target_id'
                    table = pa.Table.from_pandas(frame, preserve_index=False)
                    attrs = dict(raw_data_row_number=pa.array(raw_row_numbers),
                        citing_node_index=pa.array(spos.astype(np.int32)),
                        citing_grant_date=dates_output(sd), target_grant_date=dates_output(td),
                        citation_date_parsed=dates_output(cd), target_in_full_grant_index=pa.array(found),
                        target_primary_2016=pa.array(internal),
                        target_primary_2016_2025=pa.array(found & idx['primary'][pos]),
                        target_patent_type=pa.array([idx['type_labels'][i] if ok else None
                                                   for i, ok in zip(idx['types'][pos], found)]),
                        target_withdrawn=pa.array([x.decode() if ok else None
                                                   for x, ok in zip(idx['withdrawn'][pos], found)]),
                        lag_days_grant_to_grant=pa.array(lag, mask=~lag_known),
                        lag_negative=pa.array(lag < 0, mask=~lag_known),
                        lag_null_reason=pa.array(reason), target_boundary=pa.array(boundary),
                        record_citation_date_equals_target_grant_date=pa.array(cd == td,
                                                   mask=(cd == SENTINEL) | ~target_known),
                        record_citation_date_is_exact_grant_date=pa.array(np.zeros(n, dtype=bool)),
                        citation_direction=pa.array(['citing_patent_to_cited_patent']*n))
                    for name, array in attrs.items():
                        table = table.append_column(name, array)
                    # Boundary is retained in the file as well as encoded in its directory.
                    for name in np.unique(boundary):
                        folder = out / f'boundary={name}'
                        folder.mkdir(exist_ok=True)
                        part = table.filter(pa.array(boundary == name))
                        pq.write_table(part, folder/f'part-{chunk_number:05d}.parquet', compression='zstd')
                        files += 1
                        boundary_counts[name] += part.num_rows
                    stats['selected_raw_rows'] += n
                    stats['target_join_matched_rows'] += int(found.sum())
                    stats['target_join_unmatched_rows'] += int((~found).sum())
                    stats['grant_lag_known_rows'] += int(lag_known.sum())
                    stats['grant_lag_missing_rows'] += int((~lag_known).sum())
                    stats['grant_lag_negative_rows'] += int((lag_known & (lag < 0)).sum())
                    stats['grant_lag_zero_rows'] += int((lag_known & (lag == 0)).sum())
                    stats['record_citation_date_missing_or_invalid_rows'] += int((cd == SENTINEL).sum())
                    stats['record_citation_date_vs_grant_date_comparable_rows'] += int(((cd != SENTINEL)&target_known).sum())
                    stats['record_citation_date_differs_from_target_grant_rows'] += int(((cd != SENTINEL)&target_known&(cd != td)).sum())
                    stats['record_citation_date_day01_rows'] += int(frame['citation_date'].str.endswith('-01').sum())
                    stats['target_indexed_before1976_rows'] += int((target_known & (td < d1976)).sum())
                    stats['target_in_primary_2016_2025_rows'] += int((found & idx['primary'][pos]).sum())
                    collect_counter(stats, frame['citation_category'], 'citation_category')
                    collect_counter(stats, reason, 'lag_null_reason')
                    del table, attrs, part
                del frame
                if chunk_number == 0 or time.time()-last_checkpoint >= 15:
                    checkpoint('scanning', raw_rows_scanned=raw_total, selected_rows=selected,
                               chunk_number=chunk_number, partitions_written=files)
                    last_checkpoint = time.time()
                memory()
    assert selected == 5624578, f'Raw expected-count mismatch: {selected}'
    assert sum(boundary_counts.values()) == selected
    assert stats['target_join_matched_rows'] + stats['target_join_unmatched_rows'] == selected
    receipt = dict(status='PASS_FULL_RAW_SCAN_AND_FULL_GRANT_JOIN', raw_rows_scanned=raw_total,
        selected_raw_rows=selected, expected_selected_raw_rows=5624578,
        citing_universe_nodes=303049, partition_files=files, counts=dict(stats),
        boundary_rows=dict(boundary_counts), citation_direction='citing_patent -> cited_patent',
        lag_definition='citing actual grant day minus target actual grant day, in integer days; negative values retained',
        record_citation_date='Raw citation_date preserved separately; never substituted for actual target grant date',
        unknown_historical_coverage='Unindexed targets may predate 1976 or have other missing coverage; no pre-1976 date inferred',
        temporal_leakage='Current disambiguation cannot be treated as a historical 2016 snapshot',
        observation_date='UNKNOWN', source_release='UNKNOWN',
        peak_process_memory_bytes=memory(), elapsed_seconds=time.time()-START)
    atomic_json(HERE/'EXTRACTION_RECEIPT.json', receipt)
    checkpoint('extraction_complete', raw_rows_scanned=raw_total, selected_rows=selected)


def graph_metrics(name, rows, cols, ids, raw_rows):
    """Exact directed simple graph diagnostics; no all-pairs centrality."""
    n = len(ids)
    codes = rows.astype(np.int64) * n + cols
    unique = np.unique(codes)
    duplicate_rows = len(codes)-len(unique)
    del codes
    r = (unique // n).astype(np.int32)
    c = (unique % n).astype(np.int32)
    self_loops = int((r == c).sum())
    # COO->CSR preserves directed topology; strong/weak routines handle orientation.
    graph = sparse.coo_matrix((np.ones(len(unique), dtype=np.uint8), (r, c)), shape=(n, n)).tocsr()
    outdegree = np.diff(graph.indptr).astype(np.int32)
    indegree = np.bincount(c, minlength=n).astype(np.int32)
    reciprocal = graph.multiply(graph.T)
    weak_degree = outdegree + indegree - np.diff(reciprocal.indptr)
    # Loops do not give a node an additional weak neighbor.
    if self_loops:
        weak_degree[r[r == c]] -= 1
    del reciprocal
    component_count, labels = connected_components(graph, directed=True, connection='weak')
    sizes = np.bincount(labels)
    df = pd.DataFrame(dict(patent_id=ids.astype(str),
        is_primary_2016=np.isin(ids, pq.read_table(HERE/'CITING_UNIVERSE.parquet', columns=['patent_id'])['patent_id'].to_numpy().astype(ids.dtype)),
        in_degree=indegree, out_degree=outdegree, weak_neighbor_degree=weak_degree,
        weak_component_id=labels, weak_component_size=sizes[labels]))
    df.to_parquet(HERE/f'{name}_NODE_DIAGNOSTICS.parquet', index=False, compression='zstd')
    component_hist = Counter(int(x) for x in sizes)
    pd.DataFrame([dict(component_size=k, component_count=v) for k,v in sorted(component_hist.items())]).to_csv(
        HERE/f'{name}_COMPONENT_SIZE_COUNTS.csv', index=False)
    degree_hist = pd.DataFrame(dict(in_degree=indegree, out_degree=outdegree, weak_neighbor_degree=weak_degree))
    for field in degree_hist:
        degree_hist[field].value_counts().sort_index().rename_axis(field).rename('nodes').to_csv(HERE/f'{name}_{field.upper()}_COUNTS.csv')
    unique_table = pa.table({'citing_patent_id': pa.array(ids[r].astype(str)),
                            'cited_patent_id': pa.array(ids[c].astype(str))})
    pq.write_table(unique_table, HERE/f'{name}_UNIQUE_EDGES.parquet', compression='zstd')
    # Formula and handshake checks catch orientation / dedup errors.
    assert int(outdegree.sum()) == len(unique) == int(indegree.sum())
    assert len(df[df.is_primary_2016]) == 303049
    assert int(sizes.sum()) == n
    result = dict(graph=name, nodes=n, primary_2016_nodes=303049,
        edge_rows_in_boundary=raw_rows, valid_endpoint_edge_rows=len(rows),
        unique_directed_edges=len(unique), duplicate_ordered_edge_rows=duplicate_rows,
        self_loop_unique_edges=self_loops, zero_in_and_out_nodes=int(((indegree+outdegree)==0).sum()),
        citing_universe_zero_outdegree_nodes=int(((outdegree == 0)&df.is_primary_2016.to_numpy()).sum()),
        weak_components=int(component_count), largest_weak_component_nodes=int(sizes.max()),
        in_degree_sum=int(indegree.sum()), out_degree_sum=int(outdegree.sum()),
        weak_degree_sum=int(weak_degree.sum()), max_in_degree=int(indegree.max()),
        max_out_degree=int(outdegree.max()), peak_process_memory_bytes=memory())
    checkpoint('graph_diagnostics_complete', **result)
    return result


def diagnostics():
    receipt = json.loads((HERE/'EXTRACTION_RECEIPT.json').read_text())
    universe = pq.read_table(HERE/'CITING_UNIVERSE.parquet', columns=['patent_id'])['patent_id'].to_numpy()
    # Two passes, fixed buffers: bounded memory and all endpoint IDs preserved.
    files = sorted((HERE/'edge_attributes').glob('boundary=*/*.parquet'))
    nrows = receipt['selected_raw_rows']
    width = max(len(str(x).encode()) for x in universe)
    for path in files:
        tab = pq.read_table(path, columns=['citation_patent_id'])
        width = max(width, int(pc.max(pc.binary_length(tab['citation_patent_id'])).as_py() or 0))
    universe = np.asarray(universe, dtype=f'S{width}')
    sources = np.empty(nrows, dtype=np.int32)
    targets = np.empty(nrows, dtype=f'S{width}')
    internal = np.empty(nrows, dtype=bool)
    cursor = 0
    # Full raw-row equality audit includes sequence/category, not derived fields.
    raw_columns = ['patent_id','citation_sequence','citation_patent_id','citation_date',
                   'record_name','wipo_kind','citation_category']
    for path in files:
        tab = pq.read_table(path)
        count = len(tab)
        sl = slice(cursor, cursor+count)
        sources[sl] = tab['citing_node_index'].to_numpy()
        targets[sl] = np.asarray(tab['citation_patent_id'].to_numpy(), dtype=targets.dtype)
        internal[sl] = tab['target_primary_2016'].to_numpy()
        cursor += count
    del tab
    assert cursor == nrows
    # Empty target ID is an unresolved record, not a synthetic graph node.
    valid = targets != b''
    nodes = np.unique(np.concatenate([universe, targets[valid]]))
    source_global = np.searchsorted(nodes, universe)[sources]
    target_global = np.searchsorted(nodes, targets)
    historical = graph_metrics('HISTORICAL_TARGETS', source_global[valid], target_global[valid], nodes, nrows)
    target_internal = np.searchsorted(universe, targets[internal])
    internal_result = graph_metrics('INTERNAL_2016', sources[internal], target_internal, universe, int(internal.sum()))
    # Exact raw-row duplicate audit with on-disk SQLite unique key prevents retaining
    # millions of Python tuples and does not conflate category differences with duplicates.
    raw_duplicates = exact_raw_duplicates(files, raw_columns)
    result = dict(status='PASS_EXACT_GRAPH_DIAGNOSTICS',
        historical_target_graph=historical, internal_2016_graph=internal_result,
        raw_row_duplicates=raw_duplicates,
        unresolved_blank_target_rows=int((~valid).sum()),
        direction='citing -> cited; outdegree is references, indegree is observed 2016 incoming citations',
        historical_boundary='All eligible 2016 sources plus every nonblank referenced target, including unmatched IDs; only outgoing rows from 2016 sources observed',
        internal_boundary='Induced directed graph on all 303049 primary 2016 source nodes; only endpoints in this universe retained',
        warning='Historical targets do not have their own outgoing edges observed; this is not a complete historical citation graph',
        centrality_status='Betweenness NOT_COMPUTED; no huge BC attempted',
        peak_process_memory_bytes=memory(), elapsed_seconds=time.time()-START)
    atomic_json(HERE/'DIAGNOSTICS_RECEIPT.json', result)
    checkpoint('complete', peak_bytes=memory())


def exact_raw_duplicates(files, columns):
    import sqlite3
    dbpath = HERE/'RAW_ROW_DUPLICATE_AUDIT.sqlite'
    if dbpath.exists():
        # Rebuild this task-owned scratch table only; preserve partition evidence.
        conn = sqlite3.connect(dbpath)
        conn.execute('DROP TABLE IF EXISTS raw_rows')
    else:
        conn = sqlite3.connect(dbpath)
    conn.execute('PRAGMA cache_size=-32768')
    conn.execute('PRAGMA journal_mode=OFF')
    conn.execute('PRAGMA synchronous=OFF')
    conn.execute('CREATE TABLE raw_rows (payload BLOB PRIMARY KEY) WITHOUT ROWID')
    scanned = 0
    for fno, path in enumerate(files):
        table = pq.read_table(path, columns=columns)
        data = table.to_pandas()
        # JSON arrays provide an injective encoding of the seven original fields;
        # no hash collision assumptions are used in this exact count.
        conn.executemany('INSERT OR IGNORE INTO raw_rows VALUES (?)',
            ((json.dumps(list(row), ensure_ascii=False, separators=(',',':')).encode('utf-8'),)
             for row in data.itertuples(index=False, name=None)))
        conn.commit()
        scanned += len(data)
        if fno % 20 == 0:
            checkpoint('auditing_exact_raw_duplicates', rows_audited=scanned)
    unique = conn.execute('SELECT count(*) FROM raw_rows').fetchone()[0]
    conn.close()
    return dict(raw_rows=scanned, unique_raw_rows=unique, duplicate_raw_rows=scanned-unique,
                equality_columns=columns, method='SQLite BLOB primary key on injective JSON array of all seven raw fields; no hashes')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--stage', choices=['all','extract','diagnostics'], default='all')
    parser.add_argument('--chunksize', type=int, default=250000)
    args = parser.parse_args()
    HERE.mkdir(exist_ok=True)
    pa.set_cpu_count(2)
    pa.set_io_thread_count(2)
    try:
        if args.stage in ('all','extract'):
            extract(args.chunksize)
            gc.collect()
        if args.stage in ('all','diagnostics'):
            diagnostics()
    except Exception as exc:
        atomic_json(HERE/'FAILURE_RECEIPT.json', dict(error=repr(exc),
                    elapsed_seconds=time.time()-START, peak_bytes=PEAK))
        raise


if __name__ == '__main__':
    main()
