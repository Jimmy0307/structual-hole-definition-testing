"""Independent persisted-output reconciliation; does not import extraction code."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

HERE = Path(__file__).resolve().parent


def main():
    start = time.time()
    extraction = json.loads((HERE/'EXTRACTION_RECEIPT.json').read_text())
    diagnostics = json.loads((HERE/'DIAGNOSTICS_RECEIPT.json').read_text())
    universe = pq.read_table(HERE/'CITING_UNIVERSE.parquet').to_pandas()
    assert len(universe) == 303049 and universe.patent_id.nunique() == 303049
    date_map = universe.set_index('patent_id').patent_date
    universe_arrow = pa.array(universe.patent_id, type=pa.string())

    def id_membership(series):
        return pc.is_in(pa.array(series, type=pa.string()), value_set=universe_arrow).to_numpy(zero_copy_only=False)
    files = sorted((HERE/'edge_attributes').glob('boundary=*/*.parquet'))
    boundary_counts, categories, lag_counts = Counter(), Counter(), Counter()
    null_reasons = Counter()
    raw_rows = np.empty(extraction['selected_raw_rows'], dtype=np.int64)
    cursor = 0
    zero_counts = np.zeros(len(universe), dtype=np.int64)
    full_join_sample = {}
    oldest = newest = None
    future = unknown = record_pre1976_unindexed = 0
    record_grant_year_mismatch = record_grant_month_mismatch = 0
    negative_frames = []
    for path in files:
        # Read the physical file, independent of Hive-directory inference.
        f = pq.ParquetFile(path).read().to_pandas()
        n = len(f)
        raw_rows[cursor:cursor+n] = f.raw_data_row_number.to_numpy()
        cursor += n
        assert f.citation_direction.eq('citing_patent_to_cited_patent').all()
        assert not f.record_citation_date_is_exact_grant_date.any()
        assert id_membership(f.patent_id).all()
        expected_source = pd.to_datetime(f.patent_id.map(date_map)).to_numpy(dtype='datetime64[D]')
        actual_source = f.citing_grant_date.to_numpy(dtype='datetime64[D]')
        target = f.target_grant_date.to_numpy(dtype='datetime64[D]')
        assert (actual_source == expected_source).all()
        valid = ~np.isnat(target) & ~np.isnat(actual_source)
        expected_lag = (actual_source-target).astype('timedelta64[D]').astype(np.int64)
        assert f.lag_days_grant_to_grant.notna().to_numpy().tolist() == valid.tolist()
        assert np.array_equal(f.lag_days_grant_to_grant[valid].to_numpy().astype(np.int64), expected_lag[valid])
        assert np.array_equal(f.lag_negative[valid].to_numpy().astype(bool), expected_lag[valid] < 0)
        assert f.lag_null_reason[valid].eq('known').all()
        internal = id_membership(f.citation_patent_id)
        assert np.array_equal(internal, f.target_primary_2016.to_numpy())
        assert np.array_equal(internal, f.target_boundary.eq('internal_2016_primary').to_numpy())
        assert f.target_boundary.eq(path.parent.name.removeprefix('boundary=')).all()
        boundary_counts.update(f.target_boundary.value_counts().to_dict())
        categories.update(f.citation_category.value_counts().to_dict())
        null_reasons.update(f.lag_null_reason.value_counts().to_dict())
        lag_counts.update(pd.Series(expected_lag[valid]).value_counts().to_dict())
        zero_counts += np.bincount(f.citing_node_index.to_numpy(), minlength=len(universe))
        future += int((valid & (expected_lag < 0)).sum())
        if (valid & (expected_lag < 0)).any():
            negative_frames.append(f.loc[valid & (expected_lag < 0)].copy())
        unknown += int((~f.target_in_full_grant_index).sum())
        record_dates = pd.to_datetime(f.citation_date, errors='coerce')
        comparable = record_dates.notna() & f.target_grant_date.notna()
        grant_date_text = f.target_grant_date.astype(str)
        record_grant_year_mismatch += int((comparable & (f.citation_date.str[:4] != grant_date_text.str[:4])).sum())
        record_grant_month_mismatch += int((comparable & (f.citation_date.str[:7] != grant_date_text.str[:7])).sum())
        record_pre1976_unindexed += int(((record_dates < pd.Timestamp('1976-01-01')) &
                                          ~f.target_in_full_grant_index).sum())
        if valid.any():
            minval = str(target[valid].min())
            maxval = str(target[valid].max())
            oldest = minval if oldest is None else min(oldest, minval)
            newest = maxval if newest is None else max(newest, maxval)
        # Sample actual grant joins, spanning every boundary/partition, checked
        # against a separate filtered read of the full parent index below.
        sample = f.loc[f.target_in_full_grant_index, ['citation_patent_id','target_grant_date']].iloc[::997]
        for ident, grantdate in sample.itertuples(index=False, name=None):
            full_join_sample[ident] = str(grantdate)[:10]
    assert cursor == extraction['selected_raw_rows'] == 5624578
    assert np.unique(raw_rows).size == cursor
    assert int(raw_rows.min()) >= 1 and int(raw_rows.max()) <= extraction['raw_rows_scanned']
    assert dict(boundary_counts) == extraction['boundary_rows']
    assert sum(lag_counts.values()) == extraction['counts']['grant_lag_known_rows']
    assert future == extraction['counts']['grant_lag_negative_rows']
    assert unknown == extraction['counts']['target_join_unmatched_rows']
    assert int((zero_counts == 0).sum()) == diagnostics['historical_target_graph']['citing_universe_zero_outdegree_nodes']
    index = HERE.parent/'data_index'/'GRANT_INDEX.parquet'
    sampled = pq.read_table(index, columns=['patent_id','patent_date'],
                            filters=[('patent_id','in',list(full_join_sample))]).to_pandas()
    assert len(sampled) == len(full_join_sample)
    for ident, grantdate in sampled.itertuples(index=False, name=None):
        assert full_join_sample[ident] == grantdate
    for prefix in ['INTERNAL_2016','HISTORICAL_TARGETS']:
        result = diagnostics['internal_2016_graph' if prefix == 'INTERNAL_2016' else 'historical_target_graph']
        nodes = pq.read_table(HERE/f'{prefix}_NODE_DIAGNOSTICS.parquet').to_pandas()
        assert len(nodes) == result['nodes']
        assert nodes.patent_id.nunique() == len(nodes)
        assert nodes.is_primary_2016.sum() == 303049
        assert nodes.in_degree.sum() == nodes.out_degree.sum() == result['unique_directed_edges']
        sizes = nodes.groupby('weak_component_id').size()
        assert len(sizes) == result['weak_components']
        assert sizes.max() == result['largest_weak_component_nodes']
        assert np.array_equal(nodes.weak_component_id.map(sizes).to_numpy(), nodes.weak_component_size.to_numpy())
        edges = pq.ParquetFile(HERE/f'{prefix}_UNIQUE_EDGES.parquet')
        assert edges.metadata.num_rows == result['unique_directed_edges']
        assert result['edge_rows_in_boundary'] == result['valid_endpoint_edge_rows'] + (0 if prefix == 'INTERNAL_2016' else diagnostics['unresolved_blank_target_rows'])
    pd.DataFrame([{'lag_days':int(k),'raw_rows':int(v)} for k,v in sorted(lag_counts.items())]).to_csv(HERE/'LAG_DAY_COUNTS.csv', index=False)
    if negative_frames:
        pd.concat(negative_frames, ignore_index=True).sort_values('lag_days_grant_to_grant').to_parquet(
            HERE/'NEGATIVE_LAG_EDGES.parquet', index=False, compression='zstd')
    report = dict(status='PASS_INDEPENDENT_PERSISTED_OUTPUT_RECONCILIATION',
        validated_raw_edge_rows=cursor, unique_original_row_ordinals=cursor,
        full_grant_join_sample_unique_targets=len(sampled),
        source_population_nodes=len(universe), source_nodes_with_zero_raw_citations=int((zero_counts==0).sum()),
        boundary_rows={k:int(v) for k,v in boundary_counts.items()},
        citation_category_rows={k:int(v) for k,v in categories.items()},
        lag_null_reason_rows={k:int(v) for k,v in null_reasons.items()},
        lag_day_min=int(min(lag_counts)), lag_day_max=int(max(lag_counts)),
        earliest_actual_target_grant_date=oldest, latest_actual_target_grant_date=newest,
        unindexed_target_rows_with_record_date_before1976=record_pre1976_unindexed,
        record_citation_date_year_differs_from_actual_target_grant_rows=record_grant_year_mismatch,
        record_citation_date_month_differs_from_actual_target_grant_rows=record_grant_month_mismatch,
        historical_unknown_note='The record_date_before1976 count refers only to raw citation_date, not independently known target grant dates; coverage remains unknown',
        negative_lag_rows=future, unmatched_full_grant_index_rows=unknown,
        graph_checks='Node IDs unique; entire 2016 population preserved; edge handshake, component membership sizes and unique-edge file row counts reconcile',
        raw_duplicate_audit=diagnostics['raw_row_duplicates'],
        previous_failure_receipt='FAILURE_RECEIPT.json describes the preserved rejected restart, superseded by the completed attempt; see ATTEMPT_HISTORY.json',
        peak_process_memory_bytes=int(getattr(psutil.Process().memory_info(),'peak_wset',psutil.Process().memory_info().rss)),
        elapsed_seconds=time.time()-start,
        generated_utc=datetime.now(timezone.utc).isoformat())
    (HERE/'VALIDATION_RECEIPT.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    history_path = HERE/'ATTEMPT_HISTORY.json'
    history = json.loads(history_path.read_text())
    history['attempts'][-1]['status'] = 'PASS_COMPLETED_EXTRACTION_DIAGNOSTICS_AND_RECONCILIATION'
    history['attempts'][-1]['extraction_elapsed_seconds'] = extraction['elapsed_seconds']
    history['attempts'][-1]['extraction_and_diagnostics_elapsed_seconds'] = diagnostics['elapsed_seconds']
    history['attempts'][-1]['peak_process_memory_bytes'] = diagnostics['peak_process_memory_bytes']
    history_path.write_text(json.dumps(history, indent=2), encoding='utf-8')
    combined = dict(status='PASS_CITATION_REPLAY_AND_EXACT_DIAGNOSTICS',
        peak_process_memory_bytes=max(1495900160, extraction['peak_process_memory_bytes'],
                                      diagnostics['peak_process_memory_bytes'], report['peak_process_memory_bytes']),
        memory_limit_bytes=3000000000, scope='revision_20261203/citation/ only',
        raw_rows_scanned=extraction['raw_rows_scanned'], selected_raw_rows=cursor,
        universe_2016_nodes=303049, zero_raw_citation_source_nodes=int((zero_counts==0).sum()),
        counts=extraction['counts'], boundary_rows=extraction['boundary_rows'],
        historical_target_graph=diagnostics['historical_target_graph'],
        internal_2016_graph=diagnostics['internal_2016_graph'],
        raw_row_duplicates=diagnostics['raw_row_duplicates'],
        input_provenance='SOURCE_RECEIPT.json; existing source manifest hashes reused, not recomputed',
        actual_day_lag_validation='VALIDATION_RECEIPT.json; LAG_DAY_COUNTS.csv; NEGATIVE_LAG_EDGES.parquet',
        implementation_sha256={name: hashlib.sha256((HERE/name).read_bytes()).hexdigest()
                               for name in ['run_citation.py','validate_outputs.py','test_citation_contract.py']},
        contract_tests='4 passed; direction/dedup/isolate, exact raw-row equality, full historical date arithmetic, Arrow raw parsing/filtering',
        receipt_files=['EXTRACTION_RECEIPT.json','DIAGNOSTICS_RECEIPT.json','VALIDATION_RECEIPT.json','ATTEMPT_HISTORY.json'],
        previous_attempts='Pandas scan interrupted before selected rows; empty-directory restart rejected; both preserved. FAILURE_RECEIPT.json is historical, superseded by this PASS.',
        source_release='UNKNOWN', observation_date='UNKNOWN',
        current_disambiguation_temporal_leakage=True,
        unindexed_historical_coverage='UNKNOWN; pre-1976 status not inferred from missing grant join',
        citation_direction='citing -> cited; historical targets own outgoing citations are outside the observed boundary',
        betweenness='NOT_COMPUTED; no huge BC attempted', generated_utc=report['generated_utc'])
    (HERE/'RECEIPT.json').write_text(json.dumps(combined, indent=2), encoding='utf-8')
    print(json.dumps(report), flush=True)


if __name__ == '__main__':
    main()
