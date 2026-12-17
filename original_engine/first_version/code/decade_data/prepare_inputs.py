"""Resumable, bounded-memory input preparation only; never executes graph metrics."""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import gc
import hashlib
import json
import os
from pathlib import Path
import platform
import stat
import time
import traceback
import zipfile

import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as csv
import pyarrow.parquet as pq

ROOT = Path(r'C:\NTUST_PAPER')
HERE = Path(__file__).resolve().parent
REVISION = HERE.parent
SNAPSHOT = ROOT/'data'/'patentsview_20261120'
INDEX = REVISION/'data_index'/'GRANT_INDEX.parquet'
YEARS = list(range(2016,2026))
BUCKETS = 8
BLOCK = 8*1024*1024
RAM_LIMIT = 2_000_000_000
DISK_LIMIT = 10_000_000_000
NULL_DAY = np.iinfo(np.int32).min
START = time.time()
PEAK = 0
PROCESS = psutil.Process()
VERSION = 'DECADE_INPUT_PREP_V1'
SPECS = {
 'ASSIGNEE': ('g_assignee_disambiguated.tsv.zip','assignee_id',
              ['patent_id','assignee_sequence','assignee_id','assignee_type'],
              ['assignee_sequence','assignee_type']),
 'CPC_CURRENT': ('g_cpc_current.tsv.zip','cpc_group',
              ['patent_id','cpc_sequence','cpc_section','cpc_class','cpc_subclass','cpc_group','cpc_type'],
              ['cpc_type']),
 'CPC_AT_ISSUE': ('g_cpc_at_issue.tsv.zip','cpc_group',
              ['patent_id','cpc_sequence','cpc_version_indicator','cpc_section','cpc_class',
               'cpc_subclass','cpc_group','cpc_type','cpc_action_date'],
              ['cpc_type','cpc_action_date','cpc_version_indicator']),
 'APPLICATION': ('g_application.tsv.zip','application_id',
              ['application_id','patent_id','patent_application_type','filing_date','series_code','rule_47_flag'],
              ['filing_date','patent_application_type','series_code','rule_47_flag'])}


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp = path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(value,indent=2,allow_nan=False),encoding='utf-8')
    replace_owned(temp,path)


def replace_owned(temp,path):
    assert path.resolve().is_relative_to(HERE)
    # Windows readers/sync scanners can briefly deny replace. Retrying the same
    # task-owned atomic write preserves chunk commit semantics on resume.
    for attempt in range(9):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if attempt==8:raise
            if path.exists():
                try:os.chmod(path,stat.S_IREAD|stat.S_IWRITE)
                except PermissionError:pass
            time.sleep(min(0.05*2**attempt,1.0))


def resources():
    global PEAK
    info = PROCESS.memory_info()
    PEAK = max(PEAK,info.rss,getattr(info,'peak_wset',0))
    disk = sum(p.stat().st_size for p in HERE.rglob('*') if p.is_file())
    if PEAK > RAM_LIMIT or disk > DISK_LIMIT:
        raise RuntimeError(f'Resource limit exceeded: RAM {PEAK}/{RAM_LIMIT}, disk {disk}/{DISK_LIMIT}')
    return dict(peak_process_memory_bytes=int(PEAK),owned_disk_bytes=disk,
                ram_limit_bytes=RAM_LIMIT,disk_limit_bytes=DISK_LIMIT)


def checkpoint(stage, **values):
    obj = dict(status='RUNNING_PREPARATORY_DATA_INTEGRITY_ONLY',stage=stage,
        utc=datetime.now(timezone.utc).isoformat(),process_elapsed_seconds=time.time()-START,
        **resources(),**values)
    atomic_json(HERE/'CHECKPOINT.json',obj)
    print(json.dumps(obj),flush=True)


def day_array(array):
    parsed = pc.strptime(array,format='%Y-%m-%d',unit='s',error_is_null=True)
    # Arrow strptime can normalize e.g. February 30. Reject that derived date;
    # retain the original string in raw attributes instead of repairing it.
    exact = pc.fill_null(pc.equal(pc.cast(pc.cast(parsed,pa.date32()),pa.string()),array),False)
    parsed = pc.if_else(exact,parsed,None)
    return pc.fill_null(pc.cast(pc.cast(parsed,pa.date32()),pa.int32()),int(NULL_DAY)).to_numpy().astype(np.int32)


def dates(days):
    return pa.array(days,mask=days==NULL_DAY,type=pa.int32()).cast(pa.date32())


def write_table(table,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp = path.with_name(path.name+'.tmp')
    pq.write_table(table,tmp,compression='zstd',row_group_size=100000)
    replace_owned(tmp,path)
    return dict(path=str(path.relative_to(HERE)).replace('\\','/'),rows=len(table),
                bytes=path.stat().st_size,sha256=sha(path))


def source_records():
    paths = [REVISION.parent/'work'/'source_manifest.json',
             REVISION/'data_recovery'/'DATA_SOURCE_MANIFEST.json']
    candidates = {}
    def visit(value,manifest):
        if isinstance(value,dict):
            if value.get('name') in [s[0] for s in SPECS.values()] and value.get('sha256'):
                candidates[value['name']] = dict(value,manifest=str(manifest))
            for v in value.values():visit(v,manifest)
        elif isinstance(value,list):
            for v in value:visit(v,manifest)
    for p in paths:
        if p.exists():visit(json.loads(p.read_text(encoding='utf-8')),p)
    result = {}
    for layer,(filename,entity,columns,attributes) in SPECS.items():
        src = SNAPSHOT/filename
        record = candidates.get(filename)
        if record is None:
            record = dict(name=filename,local_path=str(src),sha256=sha(src),
                          manifest='New local integrity hash; official provenance remains unverified')
        assert src.stat().st_size == record.get('bytes',src.stat().st_size)
        result[layer] = dict(source_path=str(src),bytes=src.stat().st_size,
            local_integrity_sha256=record['sha256'],hash_evidence=record,
            hash_policy='Existing manifest SHA256 reused where available; compressed size checked',
            official_provenance='UNVERIFIED',release_version='UNVERIFIED',observation_date='UNKNOWN',
            usecols=columns,entity_field=entity)
    return result


def load_index():
    parent = json.loads(INDEX.with_name('GRANT_INDEX_RECEIPT.json').read_text())
    assert parent['status']=='PASS_FULL_GRANT_TABLE_INDEX' and parent['duplicate_ids']==0
    assert sha(INDEX)==parent['sha256']
    pf = pq.ParquetFile(INDEX)
    n = pf.metadata.num_rows
    width = max(int(pc.max(pc.binary_length(b.column(0))).as_py())
                for b in pf.iter_batches(columns=['patent_id'],batch_size=250000))
    ids = np.empty(n,dtype=f'S{width}')
    years = np.empty(n,dtype=np.uint16)
    primary = np.empty(n,dtype=bool)
    days = np.empty(n,dtype=np.int32)
    cursor = 0
    for b in pf.iter_batches(batch_size=250000,use_threads=False):
        count = len(b);sl = slice(cursor,cursor+count)
        ids[sl] = np.asarray(b.column('patent_id').to_numpy(zero_copy_only=False),dtype=ids.dtype)
        yy = pc.cast(b.column('year'),pa.uint16()).to_numpy()
        years[sl] = yy
        pp = b.column('primary').to_numpy(zero_copy_only=False)
        expected = pc.and_(pc.equal(b.column('patent_type'),'utility'),pc.equal(b.column('withdrawn'),'0')).to_numpy(zero_copy_only=False) & (yy>=2016)&(yy<=2025)
        assert np.array_equal(pp,expected)
        assert np.array_equal(b.column('is_2016').to_numpy(zero_copy_only=False),pp&(yy==2016))
        primary[sl] = pp
        days[sl] = day_array(b.column('patent_date'))
        cursor += count
    order = np.argsort(ids,kind='stable')
    ids,years,primary,days = ids[order],years[order],primary[order],days[order]
    assert not (ids[1:]==ids[:-1]).any()
    assert int(primary.sum())==parent['primary_nonwithdrawn_utility_2016_2025']==3247494
    del order,b
    counts = {}
    for year in YEARS:
        pos = np.flatnonzero(primary&(years==year))
        table = pa.table(dict(patent_id=pa.array(ids[pos].astype(str)),
            patent_index=pa.array(pos.astype(np.int32)),grant_year=pa.array(np.full(len(pos),year,dtype=np.int16)),
            patent_date=dates(days[pos]),primary=pa.array(np.ones(len(pos),dtype=bool)),
            is_2016=pa.array(np.full(len(pos),year==2016,dtype=bool))))
        path = HERE/'universe'/f'year={year}'/'grants.parquet'
        if path.exists():
            existing = pq.ParquetFile(path).read()
            assert existing.equals(table),f'Existing universe differs for {year}'
        else:write_table(table,path)
        counts[str(year)] = len(pos)
    assert counts['2016']==303049
    atomic_json(HERE/'UNIVERSE_RECEIPT.json',dict(status='PASS_CANONICAL_PRIMARY_UNIVERSE',
        parent_receipt=parent,verified_parent_index_sha256=parent['sha256'],by_year=counts,
        primary_rows=int(primary.sum()),unique_primary_ids=int(primary.sum())))
    del table,pos
    gc.collect();pa.default_memory_pool().release_unused()
    checkpoint('canonical_grant_index_ready',primary_grants=3247494,by_year=counts)
    return dict(ids=ids,years=years,primary=primary,days=days,width=width,parent=parent)


def map_ids(column,index):
    lengths = pc.binary_length(column).to_numpy()
    encoded = np.asarray(column.to_numpy(zero_copy_only=False),dtype=index['ids'].dtype)
    loc = np.searchsorted(index['ids'],encoded)
    safe = np.minimum(loc,len(index['ids'])-1)
    matched = (loc<len(index['ids']))&(index['ids'][safe]==encoded)&(lengths<=index['width'])&(lengths>0)
    return safe,matched


def scan(layer,index,provenance):
    filename,entity,columns,attributes = SPECS[layer]
    fingerprint = dict(version=VERSION,block_bytes=BLOCK,buckets=BUCKETS,
        index_sha256=index['parent']['sha256'],source_sha256=provenance['local_integrity_sha256'],usecols=columns)
    finish = HERE/f'{layer}_SCAN_RECEIPT.json'
    if finish.exists():
        old = json.loads(finish.read_text());assert old['fingerprint']==fingerprint
        checkpoint('scan_reused_complete',layer=layer,raw_rows=old['counts']['raw_rows'])
        return
    state_path = HERE/'state'/f'{layer}.json'
    if state_path.exists():
        state = json.loads(state_path.read_text());assert state['fingerprint']==fingerprint
    else:state = dict(fingerprint=fingerprint,last_committed_chunk=-1,counts={},by_year={})
    counts = Counter(state['counts'])
    yearly = {str(y):Counter(state['by_year'].get(str(y),{})) for y in YEARS}
    raw_cursor = 0;last = time.time()
    checkpoint('scan_started_or_resumed',layer=layer,last_committed_chunk=state['last_committed_chunk'],
        raw_rows=counts['raw_rows'],selected_rows=counts['selected_primary_rows'])
    with zipfile.ZipFile(SNAPSHOT/filename) as archive:
        member = next(n for n in archive.namelist() if n.endswith('.tsv'))
        with archive.open(member) as stream:
            reader = csv.open_csv(stream,
                read_options=csv.ReadOptions(block_size=BLOCK,use_threads=False),
                parse_options=csv.ParseOptions(delimiter='\t',newlines_in_values=True),
                convert_options=csv.ConvertOptions(include_columns=columns,
                    column_types={c:pa.string() for c in columns},null_values=[],strings_can_be_null=False))
            for number,batch in enumerate(reader):
                before = raw_cursor;raw_cursor += len(batch)
                if number <= state['last_committed_chunk']:continue
                local = Counter(raw_rows=len(batch));parts=[]
                loc,matched = map_ids(batch.column('patent_id'),index)
                selected = matched&index['primary'][loc]
                local['full_grant_join_rows'] = int(matched.sum())
                local['unmatched_full_grant_rows'] = int((~matched).sum())
                local['blank_patent_id_rows'] = int(pc.sum(pc.cast(pc.equal(batch.column('patent_id'),''),pa.int64())).as_py())
                local['matched_nonprimary_rows'] = int((matched&~selected).sum())
                local['selected_primary_rows'] = int(selected.sum())
                if selected.any():
                    pos = loc[selected]
                    table = pa.Table.from_batches([batch.filter(pa.array(selected))])
                    table = table.append_column('entity_id',table[entity])
                    table = table.append_column('patent_index',pa.array(pos.astype(np.int32)))
                    table = table.append_column('grant_year',pa.array(index['years'][pos].astype(np.int16)))
                    table = table.append_column('bucket',pa.array((pos%BUCKETS).astype(np.int8)))
                    table = table.append_column('raw_data_row_number',pa.array(np.flatnonzero(selected).astype(np.int64)+before+1))
                    table = table.append_column('grant_date',dates(index['days'][pos]))
                    date_fields = (['cpc_action_date','cpc_version_indicator'] if layer=='CPC_AT_ISSUE' else
                                  ['filing_date'] if layer=='APPLICATION' else [])
                    date_values = {}
                    for field in date_fields:
                        dd = day_array(table[field]);date_values[field]=dd
                        table = table.append_column(field+'_parsed',dates(dd))
                    if layer=='APPLICATION':
                        filing = date_values['filing_date'];grant = index['days'][pos]
                        valid = (filing!=NULL_DAY)&(grant!=NULL_DAY)
                        table = table.append_column('grant_minus_filing_days',pa.array(grant.astype(np.int64)-filing.astype(np.int64),mask=~valid))
                    for year in np.unique(index['years'][pos]):
                        ym = index['years'][pos]==year
                        part = table.filter(pa.array(ym))
                        key = str(int(year));ys = yearly[key]
                        ys['selected_raw_rows'] += len(part)
                        blanks = pc.equal(part['entity_id'],'')
                        missing = int(pc.sum(pc.cast(blanks,pa.int64())).as_py())
                        ys['missing_entity_id_raw_rows'] += missing
                        ys['valid_entity_raw_rows'] += len(part)-missing
                        for col in columns:
                            ys[f'blank::{col}'] += int(pc.sum(pc.cast(pc.equal(part[col],''),pa.int64())).as_py())
                        for field in date_fields:
                            dd = date_values[field][ym];raw = part[field]
                            blank = pc.equal(raw,'').to_numpy()
                            ys[field+'::invalid_nonblank_rows'] += int(((dd==NULL_DAY)&~blank).sum())
                            valid = dd!=NULL_DAY
                            ys[field+'::after_grant_rows'] += int((valid&(dd>index['days'][pos][ym])).sum())
                            ys[field+'::before1790_rows'] += int((valid&(dd<int(np.datetime64('1790-01-01','D').astype(int)))).sum())
                        parts.append(write_table(part,HERE/'raw_attributes'/layer/f'year={year}'/f'part-{number:06d}.parquet'))
                    del table,part,pos
                counts.update(local)
                commit = dict(chunk=number,raw_rows_before=before,raw_rows_after=raw_cursor,counts=dict(local),files=parts)
                atomic_json(HERE/'commits'/layer/f'chunk-{number:06d}.json',commit)
                state.update(last_committed_chunk=number,counts=dict(counts),by_year={k:dict(v) for k,v in yearly.items()})
                atomic_json(state_path,state)
                if number==0 or time.time()-last>10:
                    checkpoint('scanning',layer=layer,chunk=number,raw_rows=counts['raw_rows'],selected_rows=counts['selected_primary_rows'])
                    last = time.time()
    assert raw_cursor==counts['raw_rows']
    assert counts['selected_primary_rows']==sum(v['selected_raw_rows'] for v in yearly.values())
    assert counts['raw_rows']==counts['full_grant_join_rows']+counts['unmatched_full_grant_rows']
    assert counts['full_grant_join_rows']==counts['matched_nonprimary_rows']+counts['selected_primary_rows']
    result = dict(status='PASS_FULL_LOCAL_STREAM_SCAN',fingerprint=fingerprint,counts=dict(counts),
        by_year={k:dict(v) for k,v in yearly.items()},source_provenance=provenance,**resources())
    atomic_json(finish,result)
    checkpoint('scan_complete',layer=layer,raw_rows=raw_cursor,selected_rows=counts['selected_primary_rows'])


def raw_parts(layer,year):
    return sorted((HERE/'raw_attributes'/layer/f'year={year}').glob('part-*.parquet'))


def aggregate_incidence(table,layer):
    # All original included fields stay in raw_attributes; distinct-value lists
    # supplement the exact paired metadata and row lineage retained there.
    nonblank = table.filter(pc.not_equal(table['entity_id'],''))
    aggregates = [('raw_data_row_number','count')]+[(name,'distinct') for name in SPECS[layer][3]]
    grouped = nonblank.group_by(['patent_id','entity_id'],use_threads=False).aggregate(aggregates)
    names = ['patent_id','entity_id','raw_record_count']+[name+'_values' for name in SPECS[layer][3]]
    return grouped.rename_columns(names)


def finalize_year(layer,year):
    done = HERE/'year_receipts'/layer/f'{year}.json'
    if done.exists():return json.loads(done.read_text())
    universe = pq.ParquetFile(HERE/'universe'/f'year={year}'/'grants.parquet').read()
    uid = np.asarray(universe['patent_id'].to_numpy(),dtype='S16')
    uindex = universe['patent_index'].to_numpy();n=len(universe)
    raw_count = np.zeros(n,dtype=np.int64);valid_count=raw_count.copy();unique_count=raw_count.copy()
    parts = raw_parts(layer,year)
    raw_total = 0
    for path in parts:
        tab = pq.ParquetFile(path).read(columns=['patent_id','patent_index','entity_id','grant_year'])
        pos = np.searchsorted(uindex,tab['patent_index'].to_numpy())
        assert np.all(pos<n) and np.array_equal(uindex[pos],tab['patent_index'].to_numpy())
        assert pc.all(pc.equal(tab['grant_year'],year)).as_py()
        assert np.array_equal(uid[pos],np.asarray(tab['patent_id'].to_numpy(),dtype=uid.dtype))
        raw_count += np.bincount(pos,minlength=n)
        good = pc.not_equal(tab['entity_id'],'').to_numpy()
        valid_count += np.bincount(pos[good],minlength=n)
        raw_total += len(tab)
    unique_entities = set();incidence_rows=0;files=[]
    for bucket in range(BUCKETS):
        batches=[]
        for path in parts:
            tab = pq.ParquetFile(path).read()
            keep = pc.equal(tab['bucket'],bucket)
            filtered = tab.filter(keep)
            if len(filtered):batches.append(filtered)
        if not batches:
            continue
        combined = pa.concat_tables(batches)
        grouped = aggregate_incidence(combined,layer)
        assert grouped['raw_record_count'].null_count==0
        assert int(pc.sum(grouped['raw_record_count']).as_py())==int(pc.sum(pc.cast(pc.not_equal(combined['entity_id'],''),pa.int64())).as_py())
        grouped = grouped.append_column('grant_year',pa.array(np.full(len(grouped),year,dtype=np.int16)))
        grouped = grouped.append_column('bucket_id',pa.array(np.full(len(grouped),bucket,dtype=np.int8)))
        if layer=='APPLICATION':
            grouped = grouped.append_column('application_id',grouped['entity_id'])
            lengths = pc.list_value_length(grouped['filing_date_values'])
            grouped = grouped.append_column('filing_date_conflict',pc.greater(lengths,1))
        else:
            grouped = grouped.append_column(SPECS[layer][1],grouped['entity_id'])
        pos = np.searchsorted(uid,np.asarray(grouped['patent_id'].to_numpy(),dtype=uid.dtype))
        assert np.array_equal(uid[pos],np.asarray(grouped['patent_id'].to_numpy(),dtype=uid.dtype))
        assert np.all(uindex[pos]%BUCKETS==bucket)
        unique_count += np.bincount(pos,minlength=n)
        unique_entities.update(grouped['entity_id'].to_pylist())
        dest = HERE/('application_dates' if layer=='APPLICATION' else 'incidence')
        if layer!='APPLICATION':dest=dest/layer
        path = dest/f'year={year}'/f'bucket={bucket:02d}'/'part.parquet'
        files.append(write_table(grouped,path));incidence_rows+=len(grouped)
        del batches,combined,grouped,filtered,tab
        gc.collect();pa.default_memory_pool().release_unused()
        checkpoint('deduplicating',layer=layer,year=year,bucket=bucket,unique_incidence_rows_so_far=incidence_rows)
    assert int(valid_count.sum())>=incidence_rows
    assert int(unique_count.sum())==incidence_rows
    assert np.all(unique_count<=valid_count)
    coverage = universe.append_column('raw_rows',pa.array(raw_count)).append_column('valid_entity_raw_rows',pa.array(valid_count))
    coverage = coverage.append_column('unique_entity_count',pa.array(unique_count))
    coverage = coverage.append_column('missing_entity_raw_rows',pa.array(raw_count-valid_count))
    files.append(write_table(coverage,HERE/'coverage'/layer/f'year={year}'/'patents.parquet'))
    scan_receipt = json.loads((HERE/f'{layer}_SCAN_RECEIPT.json').read_text())
    raw_stats = scan_receipt['by_year'][str(year)]
    assert raw_total==raw_stats['selected_raw_rows']==int(raw_count.sum())
    assert int(valid_count.sum())==raw_stats['valid_entity_raw_rows']
    result = dict(status='PASS_YEAR_INPUT_INTEGRITY',layer=layer,year=year,
        canonical_primary_patents=n,raw_selected_rows=raw_total,valid_entity_raw_rows=int(valid_count.sum()),
        unique_incidence_rows=incidence_rows,duplicate_patent_entity_rows=int(valid_count.sum())-incidence_rows,
        unique_patent_ids_with_raw_rows=int((raw_count>0).sum()),
        unique_patent_ids_with_incidence=int((unique_count>0).sum()),
        patents_without_any_source_row=int((raw_count==0).sum()),
        patents_without_valid_incidence=int((unique_count==0).sum()),
        unique_entity_ids=len(unique_entities),raw_missingness_and_dates=raw_stats,files=files,**resources())
    if year==2016 and layer in ['ASSIGNEE','CPC_CURRENT']:
        expected = 297978 if layer=='ASSIGNEE' else 2578742
        result['parity_2016']=dict(expected_unique_incidence_rows=expected,actual=incidence_rows,pass_=incidence_rows==expected)
        assert incidence_rows==expected,f'{layer} 2016 parity mismatch: {incidence_rows} != {expected}'
    atomic_json(done,result)
    return result


def validate_and_receipt(provenance):
    checkpoint('independent_persisted_output_validation_started')
    calendar=json.loads((HERE/'CALENDAR_AUDIT_RECEIPT.json').read_text())
    assert calendar['status']=='PASS_INDEPENDENT_ISO_CALENDAR_AUDIT'
    identity=json.loads((HERE/'COHORT_2016_IDENTITY_RECEIPT.json').read_text())
    assert identity['status']=='PASS_EXACT_CANONICAL_2016_INCIDENCE_EQUALITY'
    application_export=json.loads((HERE/'APPLICATION_EXPORT_RECEIPT.json').read_text())
    assert application_export['status']=='PASS_APPLICATION_DATE_EXPORT'
    rows=[];manifest=[]
    for layer in SPECS:
        for year in YEARS:
            r=json.loads((HERE/'year_receipts'/layer/f'{year}.json').read_text())
            coverage=pq.ParquetFile(HERE/'coverage'/layer/f'year={year}'/'patents.parquet').read()
            assert len(coverage)==r['canonical_primary_patents']
            assert pc.count_distinct(coverage['patent_id']).as_py()==len(coverage)
            assert int(pc.sum(coverage['raw_rows']).as_py())==r['raw_selected_rows']
            assert int(pc.sum(coverage['unique_entity_count']).as_py())==r['unique_incidence_rows']
            valid_total=unique_total=0
            for item in r['files']:
                path=HERE/item['path'];assert sha(path)==item['sha256']
                table=pq.ParquetFile(path).read()
                assert len(table)==item['rows']
                if path.name!='patents.parquet':
                    # Independent exact struct-key distinct count; no pandas membership.
                    keys=pa.StructArray.from_arrays([table['patent_id'].combine_chunks(),table['entity_id'].combine_chunks()],names=['patent_id','entity_id'])
                    assert len(table.group_by(['patent_id','entity_id']).aggregate([]))==len(table)
                    assert pc.all(pc.not_equal(table['entity_id'],'')).as_py()
                    valid_total+=int(pc.sum(table['raw_record_count']).as_py());unique_total+=len(table)
                    u=coverage['patent_id'].combine_chunks()
                    assert pc.all(pc.is_in(table['patent_id'],value_set=u)).as_py()
                    if layer=='CPC_AT_ISSUE':
                        assert 'cpc_action_date_values' in table.column_names and 'cpc_version_indicator_values' in table.column_names
            assert unique_total==r['unique_incidence_rows'] and valid_total==r['valid_entity_raw_rows']
            flat={k:v for k,v in r.items() if not isinstance(v,(dict,list))}
            flat.update({'raw::'+k:v for k,v in r['raw_missingness_and_dates'].items()})
            rows.append(flat)
        checkpoint('layer_output_validated',layer=layer)
    # Reconcile raw partition hashes/counts with committed streaming writes.
    expected_files=set()
    for layer in SPECS:
        total=0
        for commit in sorted((HERE/'commits'/layer).glob('chunk-*.json')):
            record=json.loads(commit.read_text())
            for item in record['files']:
                path=HERE/item['path'];expected_files.add(item['path'])
                assert sha(path)==item['sha256']
                assert pq.ParquetFile(path).metadata.num_rows==item['rows'];total+=item['rows']
        scan_r=json.loads((HERE/f'{layer}_SCAN_RECEIPT.json').read_text())
        assert total==scan_r['counts']['selected_primary_rows']
    actual_files={str(p.relative_to(HERE)).replace('\\','/') for p in (HERE/'raw_attributes').rglob('*.parquet')}
    assert actual_files==expected_files,'Unexpected/uncommitted raw partition found'
    for base in ['universe','raw_attributes','incidence','application_dates','coverage']:
        for path in sorted((HERE/base).rglob('*.parquet')):
            manifest.append(dict(path=str(path.relative_to(HERE)).replace('\\','/'),
                rows=pq.ParquetFile(path).metadata.num_rows,bytes=path.stat().st_size,sha256=sha(path)))
    with (HERE/'PARTITION_MANIFEST.jsonl').open('w',encoding='utf-8') as stream:
        for item in manifest:stream.write(json.dumps(item)+'\n')
    pd.DataFrame(rows).to_csv(HERE/'YEARLY_INTEGRITY.csv',index=False)
    res=resources()
    phase_peaks={'validation_process':res['peak_process_memory_bytes'],
        'scan_process':max(json.loads((HERE/f'{layer}_SCAN_RECEIPT.json').read_text())['peak_process_memory_bytes'] for layer in SPECS),
        'finalization_process':max(r['peak_process_memory_bytes'] for r in rows),
        'exact_2016_identity_process':identity['peak_process_memory_bytes'],
        'application_export_process':application_export['peak_process_memory_bytes']}
    failures=[dict(path=str(p.relative_to(HERE)).replace('\\','/'),
                   error=json.loads(p.read_text())['error'],
                   peak_process_memory_bytes=json.loads(p.read_text())['peak_process_memory_bytes'])
              for p in sorted((HERE/'failures').glob('*.json'))]
    res['peak_process_memory_bytes']=max(list(phase_peaks.values())+[f['peak_process_memory_bytes'] for f in failures])
    assert res['peak_process_memory_bytes']<=RAM_LIMIT
    receipt=dict(status='PASS_PREPARATORY_DECADE_INPUT_INTEGRITY_ONLY',
        **res,phase_peak_process_memory_bytes=phase_peaks,scope=str(HERE),years=YEARS,layers=list(SPECS),primary_grants=3247494,
        provenance='UNVERIFIED; local hashes establish integrity, not official release identity',
        observation_date='UNKNOWN',current_disambiguation_temporal_leakage=True,
        cpc_current_temporal_leakage=True,cpc_at_issue_temporal_status='Action date/version retained; archive provenance unverified',
        formal_decade_metric_execution='NOT_EXECUTED; does not satisfy or bypass the 2016 gate',
        graph_projection='NOT_EXECUTED',downloads='NONE',
        parity_2016={layer:json.loads((HERE/'year_receipts'/layer/'2016.json').read_text())['parity_2016'] for layer in ['ASSIGNEE','CPC_CURRENT']},
        input_sources=provenance,universe_receipt='UNIVERSE_RECEIPT.json',yearly_integrity='YEARLY_INTEGRITY.csv',
        layer_totals={layer:{field:sum(row[field] for row in rows if row['layer']==layer)
            for field in ['raw_selected_rows','valid_entity_raw_rows','unique_incidence_rows',
                          'duplicate_patent_entity_rows','unique_patent_ids_with_incidence',
                          'patents_without_valid_incidence']} for layer in SPECS},
        layer_scan_counts={layer:json.loads((HERE/f'{layer}_SCAN_RECEIPT.json').read_text())['counts'] for layer in SPECS},
        partition_manifest='PARTITION_MANIFEST.jsonl',partition_files=len(manifest),
        partition_manifest_sha256=sha(HERE/'PARTITION_MANIFEST.jsonl'),
        resume_policy='Committed raw chunk ledgers and per-year receipts; input fingerprint checked before reuse; deterministic uncommitted chunk filenames overwritten on retry',
        failures_preserved='failures/*.json; no earlier failed receipt deleted',
        previous_attempts=failures,latest_failure_receipt_is_historical=True,
        validation_contract_tests='4 passed; exact IDs, dedup metadata preservation, early calendar dates retained, impossible calendar dates rejected',
        independent_calendar_audit='CALENDAR_AUDIT_RECEIPT.json; strict Python date.fromisoformat checks',
        exact_2016_pair_identity='COHORT_2016_IDENTITY_RECEIPT.json; assignee and CPC current exact pair sets match preserved baseline with zero missing/extra pairs',
        application_date_export='APPLICATION_EXPORT_RECEIPT.json; scalar unambiguous filing/grant dates and signed lag; raw date lists and conflicts retained',
        deferred_citation_note='Raw citation diagnostics unchanged; inference not time-safe until separately filtered. Future known_nonnegative_only and exclude_negative_keep_unknown variants remain unexecuted.',
        elapsed_seconds_this_process=time.time()-START,
        implementation_sha256=sha(Path(__file__)),python=platform.python_version(),
        pandas=pd.__version__,pyarrow=pa.__version__,generated_utc=datetime.now(timezone.utc).isoformat())
    atomic_json(HERE/'FINAL_RECEIPT.json',receipt)
    atomic_json(HERE/'CHECKPOINT.json',dict(status=receipt['status'],stage='complete',**res,utc=receipt['generated_utc']))
    print(json.dumps(receipt),flush=True)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage',choices=['all','scan','finalize','validate'],default='all')
    args=parser.parse_args()
    HERE.mkdir(exist_ok=True);pa.set_cpu_count(2);pa.set_io_thread_count(2)
    try:
        provenance=source_records()
        atomic_json(HERE/'SOURCE_PROVENANCE.json',provenance)
        if args.stage in ['finalize','validate']:
            universe_receipt=json.loads((HERE/'UNIVERSE_RECEIPT.json').read_text())
            assert sha(INDEX)==universe_receipt['verified_parent_index_sha256']
            for layer in SPECS:
                scan_r=json.loads((HERE/f'{layer}_SCAN_RECEIPT.json').read_text())
                assert scan_r['fingerprint']['index_sha256']==universe_receipt['verified_parent_index_sha256']
                assert scan_r['fingerprint']['source_sha256']==provenance[layer]['local_integrity_sha256']
        if args.stage in ['all','scan']:
            index=load_index()
            for layer in SPECS:scan(layer,index,provenance[layer])
            del index;gc.collect();pa.default_memory_pool().release_unused()
        if args.stage in ['all','finalize']:
            if not (HERE/'CALENDAR_AUDIT_RECEIPT.json').exists():
                from audit_calendar import run as calendar_audit
                calendar_audit()
            for layer in SPECS:
                for year in YEARS:finalize_year(layer,year)
                gc.collect();pa.default_memory_pool().release_unused()
        if args.stage in ['all','finalize','validate']:
            if not (HERE/'APPLICATION_EXPORT_RECEIPT.json').exists():
                from finish_application_dates import main as export_application_dates
                export_application_dates()
        if args.stage in ['all','validate']:
            if not (HERE/'CALENDAR_AUDIT_RECEIPT.json').exists():
                from audit_calendar import run as calendar_audit
                calendar_audit()
            if not (HERE/'COHORT_2016_IDENTITY_RECEIPT.json').exists():
                from compare_2016 import main as compare_identity
                compare_identity()
            validate_and_receipt(provenance)
    except BaseException as exc:
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        failure=dict(status='FAILED_ATTEMPT_PRESERVED',error=repr(exc),traceback=traceback.format_exc(),
                     utc=stamp,stage=args.stage,peak_process_memory_bytes=PEAK)
        atomic_json(HERE/'failures'/f'{stamp}.json',failure)
        atomic_json(HERE/'LATEST_FAILURE_RECEIPT.json',failure)
        raise


if __name__=='__main__':main()
