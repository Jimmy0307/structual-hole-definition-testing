"""Separate calendar-order edge views, reading only completed citation Parquet.

Writes only this directory. Raw graphs, source partitions, and citing IDs remain
unchanged. No source ZIP is opened and no causal interpretation is established.
"""
from collections import Counter
from datetime import datetime, timezone
import gc
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import time
import traceback

import numpy as np
import psutil
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
from scipy import sparse
from scipy.sparse.csgraph import connected_components

HERE=Path(__file__).resolve().parent
RAW=HERE.parent
VARIANTS=['exclude_negative_keep_unknown','known_nonnegative_only']
START=time.time()
PEAK=0
LIMIT=2_000_000_000
NULL_DAY=np.iinfo(np.int32).min
VERSION='CITATION_CALENDAR_BOUNDARY_V1'


def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def replace_owned(temp,path):
    assert path.resolve().is_relative_to(HERE)
    for attempt in range(9):
        try:temp.replace(path);return
        except PermissionError:
            if attempt==8:raise
            if path.exists():
                try:os.chmod(path,stat.S_IWRITE|stat.S_IREAD)
                except PermissionError:pass
            time.sleep(min(0.05*2**attempt,1.0))


def write_json(path,obj):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.tmp')
    temp.write_text(json.dumps(obj,indent=2,allow_nan=False),encoding='utf-8')
    replace_owned(temp,path)


def memory():
    global PEAK
    info=psutil.Process().memory_info()
    PEAK=max(PEAK,info.rss,getattr(info,'peak_wset',0))
    assert PEAK<=LIMIT,f'Memory limit exceeded: {PEAK}'
    return int(PEAK)


def checkpoint(stage,**kwargs):
    obj=dict(stage=stage,utc=datetime.now(timezone.utc).isoformat(),elapsed_seconds=time.time()-START,
             peak_process_memory_bytes=memory(),**kwargs)
    write_json(HERE/'CHECKPOINT.json',obj)
    print(json.dumps(obj),flush=True)


def write_table(table,path):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.tmp')
    pq.write_table(table,temp,compression='zstd',row_group_size=100000)
    replace_owned(temp,path)
    return dict(path=str(path.relative_to(HERE)).replace('\\','/'),rows=len(table),
                bytes=path.stat().st_size,sha256=sha(path))


def variant_masks(lags,known):
    negative=known&(lags<0)
    return dict(exclude_negative_keep_unknown=~negative,
                known_nonnegative_only=known&(lags>=0))


def exact_lookup(values,sorted_ids):
    lengths=pc.binary_length(values).to_numpy(zero_copy_only=False)
    encoded=np.asarray(values.to_numpy(zero_copy_only=False),dtype=sorted_ids.dtype)
    pos=np.searchsorted(sorted_ids,encoded)
    assert (pos<len(sorted_ids)).all()
    assert (lengths<=sorted_ids.dtype.itemsize).all() and np.array_equal(sorted_ids[pos],encoded)
    return pos.astype(np.int32)


def read_arrays(table):
    s=pc.fill_null(pc.cast(table['citing_grant_date'],pa.int32()),int(NULL_DAY)).to_numpy()
    t=pc.fill_null(pc.cast(table['target_grant_date'],pa.int32()),int(NULL_DAY)).to_numpy()
    known=(s!=NULL_DAY)&(t!=NULL_DAY)
    lag=s.astype(np.int64)-t.astype(np.int64)
    assert np.array_equal(pc.is_valid(table['lag_days_grant_to_grant']).to_numpy(),known)
    observed=pc.fill_null(table['lag_days_grant_to_grant'],0).to_numpy()
    assert np.array_equal(observed[known],lag[known])
    assert np.array_equal(pc.fill_null(table['lag_negative'],False).to_numpy(),known&(lag<0))
    return lag,known


def main():
    HERE.mkdir(exist_ok=True);pa.set_cpu_count(2);pa.set_io_thread_count(2)
    extraction=json.loads((RAW/'EXTRACTION_RECEIPT.json').read_text())
    diagnostic=json.loads((RAW/'DIAGNOSTICS_RECEIPT.json').read_text())
    raw_universe=pq.ParquetFile(RAW/'CITING_UNIVERSE.parquet').read()
    assert len(raw_universe)==303049
    universe_ids=np.asarray(raw_universe['patent_id'].to_numpy(),dtype='S16')
    assert len(np.unique(universe_ids))==303049
    raw_nodes=pq.ParquetFile(RAW/'HISTORICAL_TARGETS_NODE_DIAGNOSTICS.parquet').read(columns=['patent_id'])
    width=int(pc.max(pc.binary_length(raw_nodes['patent_id'])).as_py())
    node_ids=np.asarray(raw_nodes['patent_id'].to_numpy(),dtype=f'S{width}')
    assert np.all(node_ids[1:]>node_ids[:-1])
    citing_global=exact_lookup(raw_universe['patent_id'],node_ids)
    n=len(node_ids)
    assert n==diagnostic['historical_target_graph']['nodes']==2139876
    global_to_citing=np.full(n,-1,dtype=np.int32)
    global_to_citing[citing_global]=np.arange(303049,dtype=np.int32)
    files=sorted((RAW/'edge_attributes').glob('boundary=*/*.parquet'))
    assert len(files)==111
    protected=[RAW/'CITING_UNIVERSE.parquet',RAW/'HISTORICAL_TARGETS_NODE_DIAGNOSTICS.parquet',
        RAW/'EXTRACTION_RECEIPT.json',RAW/'DIAGNOSTICS_RECEIPT.json',RAW/'SOURCE_RECEIPT.json',RAW/'RECEIPT.json',
        RAW/'HISTORICAL_TARGETS_UNIQUE_EDGES.parquet',RAW/'INTERNAL_2016_UNIQUE_EDGES.parquet']+files
    before={str(p):dict(bytes=p.stat().st_size,sha256=sha(p)) for p in protected}
    write_json(HERE/'INPUT_MANIFEST.json',dict(version=VERSION,protected_inputs=before))
    shutil.copyfile(RAW/'CITING_UNIVERSE.parquet',HERE/'CITING_UNIVERSE.parquet')
    assert sha(HERE/'CITING_UNIVERSE.parquet')==before[str(RAW/'CITING_UNIVERSE.parquet')]['sha256']
    total=extraction['selected_raw_rows']
    sources=np.empty(total,dtype=np.int32);targets=np.empty(total,dtype=np.int32)
    known_all=np.empty(total,dtype=bool);negative_all=np.empty(total,dtype=bool)
    row_ids=np.empty(total,dtype=np.int64)
    stats={name:Counter() for name in VARIANTS}
    boundaries={name:Counter() for name in VARIANTS}
    excluded=[];cursor=0;output_manifest=[]
    checkpoint('saved_partition_scan_started',input_partitions=111,input_rows=total,citing_nodes=303049)
    for fno,path in enumerate(files):
        table=pq.ParquetFile(path).read()
        count=len(table);sl=slice(cursor,cursor+count)
        lag,known=read_arrays(table)
        source=table['citing_node_index'].to_numpy().astype(np.int32)
        assert (source>=0).all() and (source<303049).all()
        assert np.array_equal(universe_ids[source],np.asarray(table['patent_id'].to_numpy(),dtype=universe_ids.dtype))
        target=exact_lookup(table['citation_patent_id'],node_ids)
        assert pc.all(pc.equal(table['citation_direction'],'citing_patent_to_cited_patent')).as_py()
        masks=variant_masks(lag,known)
        sources[sl]=source;targets[sl]=target;known_all[sl]=known;negative_all[sl]=known&(lag<0)
        row_ids[sl]=table['raw_data_row_number'].to_numpy()
        if (known&(lag<0)).any():excluded.append(table.filter(pa.array(known&(lag<0))))
        signature=dict(version=VERSION,input_path=str(path),input_sha256=before[str(path)]['sha256'],
                       universe_sha256=before[str(RAW/'CITING_UNIVERSE.parquet')]['sha256'])
        commit_path=HERE/'commits'/f'part-{fno:03d}.json'
        old=json.loads(commit_path.read_text()) if commit_path.exists() else None
        if old:assert old['signature']==signature
        products=[]
        for name,mask in masks.items():
            kept=int(mask.sum())
            stats[name]['raw_rows_retained']+=kept
            stats[name]['known_nonnegative_rows_retained']+=int((mask&known).sum())
            stats[name]['unknown_lag_rows_retained']+=int((mask&~known).sum())
            stats[name]['negative_lag_rows_retained']+=int((mask&known&(lag<0)).sum())
            counts=Counter(table['target_boundary'].filter(pa.array(mask)).to_pylist())
            boundaries[name].update(counts)
            if kept:
                dest=HERE/'views'/name/'edge_attributes'/path.parent.name/path.name
                if old:
                    item=next(i for i in old['files'] if i['variant']==name)
                    assert (HERE/item['path']).exists() and sha(HERE/item['path'])==item['sha256']
                    assert item['rows']==kept
                else:
                    part=table.filter(pa.array(mask)).replace_schema_metadata(None)
                    part=part.append_column('temporal_boundary_view',pa.array([name]*kept))
                    item=write_table(part,dest);item['variant']=name
                    del part
                products.append(item);output_manifest.append(item)
        if not old:write_json(commit_path,dict(signature=signature,files=products))
        cursor+=count
        if fno%10==0:checkpoint('saved_partitions_filtered',partitions_processed=fno+1,raw_rows_processed=cursor,
                              variant_retained_rows={k:v['raw_rows_retained'] for k,v in stats.items()})
        del table
    assert cursor==total==5624578
    assert len(np.unique(row_ids))==total
    assert int(known_all.sum())==5300634 and int(negative_all.sum())==32
    assert int((~known_all).sum())==323944
    excluded_table=pa.concat_tables(excluded)
    assert len(excluded_table)==32
    excluded_boundaries=Counter(excluded_table['target_boundary'].to_pylist())
    assert dict(excluded_boundaries)=={'future_after_2016_indexed':31,'internal_2016_primary':1}
    write_table(excluded_table,HERE/'EXCLUDED_NEGATIVE_EDGES.parquet')
    all_codes=citing_global[sources].astype(np.int64)*n+targets
    raw_unique=np.unique(all_codes)
    assert len(raw_unique)==diagnostic['historical_target_graph']['unique_directed_edges']==5624467
    assert int((global_to_citing[targets]>=0).sum())==10580
    results={}
    for name in VARIANTS:
        mask=(~negative_all) if name=='exclude_negative_keep_unknown' else (known_all&~negative_all)
        unique=np.unique(all_codes[mask]);r=(unique//n).astype(np.int32);c=(unique%n).astype(np.int32)
        rs=global_to_citing[r];assert (rs>=0).all()
        outgoing=np.bincount(rs,minlength=303049)
        internal=global_to_citing[c]>=0
        ci=global_to_citing[c[internal]];ri=rs[internal]
        internal_out=np.bincount(ri,minlength=303049)
        internal_in=np.bincount(ci,minlength=303049)
        graph=sparse.coo_matrix((np.ones(len(unique),dtype=np.uint8),(r,c)),shape=(n,n)).tocsr()
        components,labels=connected_components(graph,directed=True,connection='weak')
        sizes=np.bincount(labels)
        incident=(np.diff(graph.indptr)+np.bincount(c,minlength=n))>0
        small=sparse.coo_matrix((np.ones(len(ri),dtype=np.uint8),(ri,ci)),shape=(303049,303049)).tocsr()
        small_components,small_labels=connected_components(small,directed=True,connection='weak')
        small_sizes=np.bincount(small_labels)
        nodes=raw_universe.replace_schema_metadata(None)
        for field,values in dict(citing_node_index=np.arange(303049,dtype=np.int32),
            unique_out_degree_all_targets=outgoing,unique_out_degree_internal_2016=internal_out,
            unique_in_degree_internal_2016=internal_in,internal_weak_component_id=small_labels,
            internal_weak_component_size=small_sizes[small_labels]).items():
            nodes=nodes.append_column(field,pa.array(values))
        write_table(nodes,HERE/'views'/name/'CITING_NODE_DIAGNOSTICS.parquet')
        edges=pa.table(dict(citing_patent_id=pc.take(raw_nodes['patent_id'],pa.array(r)),
            cited_patent_id=pc.take(raw_nodes['patent_id'],pa.array(c)),
            citing_node_index=pa.array(rs)))
        write_table(edges,HERE/'views'/name/'UNIQUE_DIRECTED_EDGES.parquet')
        removed=np.setdiff1d(raw_unique,unique,assume_unique=True)
        result=dict(status='PASS_CALENDAR_ORDER_BOUNDARY',**dict(stats[name]),
            raw_rows_excluded=total-stats[name]['raw_rows_retained'],
            unique_directed_edges=len(unique),duplicate_ordered_edge_rows=stats[name]['raw_rows_retained']-len(unique),
            raw_unique_edges_removed=len(removed),citing_universe_nodes=303049,
            citing_nodes_zero_outdegree=int((outgoing==0).sum()),
            retained_target_boundary_rows=dict(boundaries[name]),
            internal_2016_nodes=303049,internal_2016_unique_edges=int(internal.sum()),
            internal_2016_weak_components=int(small_components),
            internal_2016_largest_component_nodes=int(small_sizes.max()),
            fixed_raw_historical_node_universe=n,incident_historical_nodes=int(incident.sum()),
            fixed_raw_historical_weak_components=int(components),
            fixed_raw_historical_largest_component_nodes=int(sizes.max()),
            historical_node_policy='Raw historical node universe held fixed, including newly isolated targets; source IDs/indices remain the original 303049 citing universe',
            direction='citing -> cited; only outgoing references of 2016 source cohort observed',
            causal_claim='NONE',official_observation_date='UNKNOWN',official_release='UNKNOWN')
        assert result['negative_lag_rows_retained']==0 and result['internal_2016_unique_edges']==10579
        assert int(outgoing.sum())==len(unique)
        assert int(internal_out.sum())==int(internal_in.sum())==10579
        results[name]=result
        write_json(HERE/'views'/name/'DIAGNOSTICS_RECEIPT.json',result)
        checkpoint('variant_diagnostics_complete',variant=name,edge_rows=result['raw_rows_retained'],
                   unique_edges=len(unique),citing_nodes=303049)
        del graph,small,nodes,edges,unique,r,c,rs,labels,sizes,small_labels,small_sizes,removed
        gc.collect();pa.default_memory_pool().release_unused()
    assert stats['exclude_negative_keep_unknown']['raw_rows_retained']==5624546
    assert stats['known_nonnegative_only']['raw_rows_retained']==5300602
    # Independent persisted predicates and exact source-row identity: source IDs
    # uniquely identify raw rows, and retained row sets must equal their masks.
    validation={}
    for name in VARIANTS:
        retained=[];unknown=negative=0
        for item in output_manifest:
            if item['variant']!=name:continue
            path=HERE/item['path'];assert sha(path)==item['sha256']
            part=pq.ParquetFile(path).read(columns=['raw_data_row_number','citing_node_index','patent_id',
                'lag_days_grant_to_grant','citing_grant_date','target_grant_date','lag_negative'])
            lag,known=read_arrays(part)
            assert not (known&(lag<0)).any()
            if name=='known_nonnegative_only':assert known.all()
            retained.append(part['raw_data_row_number'].to_numpy())
            unknown+=int((~known).sum());negative+=int((known&(lag<0)).sum())
            idx=part['citing_node_index'].to_numpy()
            assert np.array_equal(universe_ids[idx],np.asarray(part['patent_id'].to_numpy(),dtype=universe_ids.dtype))
        actual=np.sort(np.concatenate(retained))
        expected_mask=(~negative_all) if name=='exclude_negative_keep_unknown' else (known_all&~negative_all)
        assert np.array_equal(actual,np.sort(row_ids[expected_mask]))
        assert len(np.unique(actual))==len(actual)
        validation[name]=dict(status='PASS_EXACT_RAW_ROW_ID_SET_AND_PREDICATE_RECONCILIATION',
            validated_rows=len(actual),unknown_rows=unknown,negative_rows=negative)
    after={str(p):dict(bytes=p.stat().st_size,sha256=sha(p)) for p in protected}
    assert before==after,'Protected raw input changed during derived-view construction'
    write_json(HERE/'OUTPUT_PARTITION_MANIFEST.json',output_manifest)
    receipt=dict(status='PASS_SCOPED_CITATION_CALENDAR_BOUNDARY_VIEWS',scope=str(HERE),
        input_parquet_partitions=111,raw_archive_scans=0,input_raw_rows=total,
        variants=results,validation=validation,negative_rows_excluded=32,
        negative_boundary_counts=dict(excluded_boundaries),raw_input_hashes_unchanged=True,
        citing_universe_nodes=303049,citing_universe_hash_identical_to_raw=True,
        input_manifest='INPUT_MANIFEST.json',output_manifest='OUTPUT_PARTITION_MANIFEST.json',
        peak_process_memory_bytes=memory(),memory_limit_bytes=LIMIT,
        owned_disk_bytes=sum(p.stat().st_size for p in HERE.rglob('*') if p.is_file()),
        official_provenance='UNVERIFIED inherited from completed raw extraction',
        official_observation_date='UNKNOWN',official_release='UNKNOWN',
        current_disambiguation_temporal_leakage=True,
        interpretation='Calendar-order filters only; keeping unknown lags does not validate their timing. Known nonnegative grant lag does not establish citation-event date, an as-of snapshot, or causal identification.',
        causal_claim='NONE',betweenness='NOT_COMPUTED',elapsed_seconds=time.time()-START,
        script_sha256=sha(Path(__file__)),generated_utc=datetime.now(timezone.utc).isoformat())
    write_json(HERE/'FINAL_RECEIPT.json',receipt)
    checkpoint('complete',status=receipt['status'],peak_bytes=memory())


if __name__=='__main__':
    try:main()
    except BaseException as exc:
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        write_json(HERE/'failures'/f'{stamp}.json',dict(error=repr(exc),traceback=traceback.format_exc(),peak_process_memory_bytes=PEAK))
        raise
