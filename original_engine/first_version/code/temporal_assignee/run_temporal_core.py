"""Accepted observed-assignee binary core, sequential sparse temporal windows."""
import os
for _name in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS',
              'VECLIB_MAXIMUM_THREADS','BLIS_NUM_THREADS','ARROW_NUM_THREADS'):
    os.environ[_name]='1'
import argparse
import csv
import gc
import gzip
import hashlib
import importlib.util
import json
import math
import platform
import sys
import time
import traceback
from collections import defaultdict
from datetime import datetime,timezone
from itertools import combinations
from pathlib import Path
sys.dont_write_bytecode=True

import numpy as np
import pandas as pd
import psutil
import pyarrow as pa
import pyarrow.parquet as pq
pa.set_cpu_count(1)
pa.set_io_thread_count(1)

ROOT=Path(__file__).resolve().parent
REV=ROOT.parent
DATA=REV/'decade_data'
PARENT_CODE=REV/'metrics_v2.py'
PRESERVED=Path('C:/NTUST_PAPER/data/structural_hole_measurement_benchmark_20261202/pilot_2016/assignee_incidence_2016.tsv.gz')
RAM_LIMIT=2_000_000_000
PROCESS=psutil.Process()
AFFINITY_AVAILABLE=PROCESS.cpu_affinity()
PROCESS.cpu_affinity(AFFINITY_AVAILABLE[-2:])
PEAK_RSS=0
PEAK_THREADS=0
spec=importlib.util.spec_from_file_location('accepted_parent_metrics',PARENT_CODE)
parent=importlib.util.module_from_spec(spec)
spec.loader.exec_module(parent)


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):
            h.update(b)
    return h.hexdigest()


def clean(value):
    if isinstance(value,dict):return {str(k):clean(v) for k,v in value.items()}
    if isinstance(value,(tuple,list,np.ndarray)):return [clean(v) for v in value]
    if isinstance(value,np.generic):return clean(value.item())
    if isinstance(value,float) and not math.isfinite(value):return None
    return value


def write_json(path,value):
    path=Path(path).resolve()
    if not path.is_relative_to(ROOT):raise ValueError('Write outside temporal_assignee')
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(clean(value),indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
    for attempt in range(20):
        try:
            tmp.replace(path)
            break
        except PermissionError:
            if attempt==19:
                if path.name=='PROGRESS.json':
                    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
                    snapshot=path.with_name('PROGRESS.'+stamp+'.json')
                    snapshot.write_text(json.dumps(clean(value),indent=2)+'\n',encoding='utf-8')
                    return
                raise
            time.sleep(.1)


def resource():
    global PEAK_RSS,PEAK_THREADS
    info=PROCESS.memory_info()
    PEAK_RSS=max(PEAK_RSS,info.rss,getattr(info,'peak_wset',0))
    PEAK_THREADS=max(PEAK_THREADS,PROCESS.num_threads())
    if info.rss>RAM_LIMIT or PEAK_RSS>RAM_LIMIT:
        raise MemoryError(f'Observed memory exceeds {RAM_LIMIT}: {info}')
    return dict(rss_bytes=info.rss,peak_rss_bytes=PEAK_RSS,process_threads=PROCESS.num_threads(),
                peak_process_threads=PEAK_THREADS,algorithm_workers=1,blas_threads=1,arrow_cpu_threads=1,
                allowed_logical_processors=PROCESS.cpu_affinity(),compute_processor_budget=2,
                native_thread_note='Windows/runtime idle helper threads are counted separately from sequential compute and capped CPU affinity',
                ram_limit_bytes=RAM_LIMIT,dense_n_by_n_arrays=0)


def progress(stage,**kwargs):
    payload=dict(status='RUNNING',stage=stage,utc=datetime.now(timezone.utc).isoformat(),**resource(),**kwargs)
    try:
        write_json(ROOT/'PROGRESS.json',payload)
    except PermissionError:
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        (ROOT/('PROGRESS.'+stamp+'.json')).write_text(json.dumps(clean(payload),indent=2)+'\n',encoding='utf-8')


def io_compatible_fingerprints(old_fp,new_fp):
    allowed={'651dbebe4ff0d830d01361ac961a390647916946093e76d46c74d45ccfdee542',
             '079b4778a9fa0510d7252488cdcb8d450d90f64db685791cb39722b81a5d82ee'}
    exclude={'runner_sha256','fingerprint_sha256'}
    return old_fp['runner_sha256'] in allowed and {k:v for k,v in old_fp.items() if k not in exclude}=={k:v for k,v in new_fp.items() if k not in exclude}


def load_finalized(year):
    receipt_path=DATA/'year_receipts'/'ASSIGNEE'/f'{year}.json'
    if not receipt_path.is_file():raise FileNotFoundError(f'Year not finalized: {receipt_path}')
    receipt=json.loads(receipt_path.read_text())
    if receipt.get('status')!='PASS_YEAR_INPUT_INTEGRITY' or receipt.get('layer')!='ASSIGNEE' or receipt.get('year')!=year:
        raise ValueError(f'Unaccepted year receipt: {receipt_path}')
    files=[]
    for record in receipt['files']:
        if not record['path'].startswith('incidence/ASSIGNEE/'):
            continue
        path=DATA/record['path']
        if not path.is_file() or sha(path)!=record['sha256']:
            raise ValueError(f'Finalized partition hash mismatch: {path}')
        if pq.ParquetFile(path).metadata.num_rows!=record['rows']:
            raise ValueError(f'Finalized partition row mismatch: {path}')
        files.append(dict(path=str(path),rows=record['rows'],sha256=record['sha256']))
    if sum(f['rows'] for f in files)!=receipt['unique_incidence_rows']:
        raise ValueError('Incomplete finalized year partition set')
    return receipt,files,dict(path=str(receipt_path),sha256=sha(receipt_path))


def input_fingerprint(years):
    receipts=[];partitions=[]
    for year in years:
        _,files,receipt=load_finalized(year)
        receipts.append(receipt);partitions.extend(files)
    fp=dict(years=list(years),parent_code_sha256=sha(PARENT_CODE),runner_sha256=sha(Path(__file__)),
            acceptance_gate_sha256=sha(REV/'2016_ASSIGNEE_CORE_ACCEPTANCE.md'),
            protocol_amendment_sha256=sha(REV/'PROTOCOL_AMENDMENT.md'),
            year_receipts=receipts,partitions=partitions,variant='binary_undirected_O_equals_1')
    fp['fingerprint_sha256']=hashlib.sha256(json.dumps(fp,sort_keys=True).encode()).hexdigest()
    return fp


def build_graph(years,out,fingerprint,save=True):
    started=time.perf_counter()
    ids=[];lookup={};g=[];aff=[];strength=[];edges=defaultdict(int)
    uf=[];size=[]
    def add(n):
        if n in lookup:return lookup[n]
        i=len(ids);lookup[n]=i;ids.append(n);g.append(set());aff.append(0);strength.append(0);uf.append(i);size.append(1)
        return i
    def find(i):
        while uf[i]!=i:
            uf[i]=uf[uf[i]];i=uf[i]
        return i
    def union(a,b):
        a,b=find(a),find(b)
        if a==b:return
        if size[a]<size[b]:a,b=b,a
        uf[b]=a;size[a]+=size[b]
    writer=None;incidence_rows=raw_rows=patents=0;team_sizes=defaultdict(int)
    incidence_tmp=out/'INCIDENCE.parquet.tmp'
    try:
        for item in fingerprint['partitions']:
            path=Path(item['path'])
            tab=pq.ParquetFile(path).read(use_threads=False)
            if not set(tab['grant_year'].to_pylist()).issubset(set(years)):
                raise ValueError('Partition year mismatch')
            if save:
                if writer is None:writer=pq.ParquetWriter(incidence_tmp,tab.schema,compression='zstd')
                writer.write_table(tab)
            frame=tab.select(['patent_id','entity_id','raw_record_count']).to_pandas(use_threads=False)
            if frame[['patent_id','entity_id']].duplicated().any():raise ValueError('Duplicate finalized incidence')
            teams=frame.groupby('patent_id',sort=False).entity_id.agg(list)
            incidence_rows+=len(frame);raw_rows+=int(frame.raw_record_count.sum());patents+=len(teams)
            for members in teams:
                node_codes=[add(n) for n in sorted(members)]
                team_sizes[len(node_codes)]+=1
                for i in node_codes:aff[i]+=1
                for a,b in combinations(node_codes,2):
                    edge=(min(a,b),max(a,b));edges[edge]+=1
                    strength[a]+=1;strength[b]+=1
                    if b not in g[a]:
                        g[a].add(b);g[b].add(a);union(a,b)
            progress('projecting',window=out.name,years=years,incidence_rows=incidence_rows,
                     nodes=len(ids),binary_edges=len(edges),partitions_complete=path.as_posix())
            del frame,teams,tab
            gc.collect()
    finally:
        if writer:writer.close()
    if save:incidence_tmp.replace(out/'INCIDENCE.parquet')
    comps=defaultdict(list)
    for i in range(len(ids)):comps[find(i)].append(i)
    groups=sorted(comps.values(),key=lambda a:(-len(a),min(ids[i] for i in a)))
    component=np.empty(len(ids),dtype=np.int32)
    for j,members in enumerate(groups):component[members]=j
    degrees=np.fromiter((len(x) for x in g),dtype=np.int64)
    diag=dict(window=out.name,years=years,incidence_rows=incidence_rows,raw_incidence_rows=raw_rows,
         duplicate_raw_incidence_rows=raw_rows-incidence_rows,observed_patents=patents,nodes=len(ids),
         edges=len(edges),isolates=int((degrees==0).sum()),degree1=int((degrees==1).sum()),
         degree_ge2=int((degrees>=2).sum()),components=len(groups),largest_component=len(groups[0]) if groups else 0,
         max_degree=int(degrees.max()) if len(degrees) else 0,max_strength=max(strength,default=0),
         sum_alter_pairs=int(np.sum(degrees*(degrees-1)//2)),
         projected_weight_sum=sum(edges.values()),team_size_counts=dict(team_sizes),
         graph_build_elapsed_seconds=time.perf_counter()-started)
    if save:
        rows=[];edge_writer=None
        for (a,b),w in sorted(edges.items()):
            left,right=sorted([ids[a],ids[b]])
            rows.append(dict(node_u=left,node_v=right,shared_patent_count=w,
                             projection='binary_joint_assignee_undirected',binary_edge=True))
            if len(rows)>=10000:
                t=pa.Table.from_pylist(rows)
                if edge_writer is None:edge_writer=pq.ParquetWriter(out/'PROJECTION_EDGES.parquet',t.schema,compression='zstd')
                edge_writer.write_table(t);rows=[];resource()
        if rows:
            t=pa.Table.from_pylist(rows)
            if edge_writer is None:edge_writer=pq.ParquetWriter(out/'PROJECTION_EDGES.parquet',t.schema,compression='zstd')
            edge_writer.write_table(t)
        if edge_writer:edge_writer.close()
        pd.DataFrame([dict(component=j,nodes=len(m),nonisolates=sum(len(g[i])>0 for i in m),
                           min_node_id=min(ids[i] for i in m)) for j,m in enumerate(groups)]).to_parquet(
                           out/'COMPONENT_COUNTS.parquet',index=False)
        write_json(out/'NETWORK_DIAGNOSTICS.json',diag)
        write_json(out/'LAYER_METADATA.json',dict(window=out.name,years=years,
           incidence='deduplicated patent/entity relations; raw multiplicities and original attribute lists retained',
           observed_universe_only=True,graph='binary undirected joint-assignee ownership proxy',
           strength='sum shared-grant multiplicities over distinct alters',
           membership='number of distinct observed grants incident to assignee within window, includes singleton grants',
           disambiguation='current retrospective entity disambiguation; not as-of-year release',
           official_release_status='UNVERIFIED',historical_release_identity='UNKNOWN',
           global_BC_status='NOT_COMPUTED_BY_SCOPE',full_benchmark_status='NOT_ACCEPTED_OTHER_LAYERS_FAMILIES_MISSING'))
    return ids,g,aff,strength,component,edges,diag


def verify_2016():
    out=ROOT/'parity_2016';out.mkdir(parents=True,exist_ok=True)
    fp=input_fingerprint([2016])
    baseline_hash=sha(PRESERVED)
    prepared=set()
    for record in fp['partitions']:
        tab=pq.ParquetFile(record['path']).read(columns=['patent_id','entity_id'],use_threads=False)
        prepared.update(zip(tab['patent_id'].to_pylist(),tab['entity_id'].to_pylist()))
    baseline=set();raw_baseline=0;baseline_years=set();populations=set()
    with gzip.open(PRESERVED,'rt',encoding='utf-8',newline='') as f:
        for row in csv.DictReader(f,delimiter='\t'):
            raw_baseline+=1;baseline.add((row['patent_id'],row['entity_id']))
            baseline_years.add(row['year']);populations.add(row['population'])
    universe_path=DATA/'universe'/'year=2016'/'grants.parquet'
    u=pq.ParquetFile(universe_path).read(use_threads=False).to_pandas(use_threads=False)
    valid_patents=set(u.loc[u.primary & (u.grant_year==2016),'patent_id'])
    missing=baseline-prepared;extra=prepared-baseline
    result=dict(status='RUNNING',baseline_path=str(PRESERVED),baseline_sha256=baseline_hash,
        prepared_fingerprint=fp,baseline_rows=raw_baseline,baseline_unique_rows=len(baseline),
        prepared_unique_rows=len(prepared),missing_pairs=len(missing),extra_pairs=len(extra),
        primary_grant_coverage=len(valid_patents),primary_only=all(p in valid_patents for p,n in prepared),
        baseline_years=sorted(baseline_years),baseline_population_labels=sorted(populations))
    if missing or extra or len(prepared)!=297978 or not result['primary_only']:
        result['status']='FAIL_INCIDENCE_PARITY_ABORT_TEMPORAL'
        write_json(out/'PARITY_RECEIPT.json',result)
        pd.DataFrame(list(missing)[:1000],columns=['patent_id','entity_id']).to_csv(out/'MISSING_PAIR_EXAMPLES.csv',index=False)
        pd.DataFrame(list(extra)[:1000],columns=['patent_id','entity_id']).to_csv(out/'EXTRA_PAIR_EXAMPLES.csv',index=False)
        raise ValueError('2016 incidence parity failed')
    baseline_graph=defaultdict(set)
    teams=defaultdict(set)
    for patent,node in baseline:teams[patent].add(node);baseline_graph[node]
    for members in teams.values():
        for a,b in combinations(members,2):baseline_graph[a].add(b);baseline_graph[b].add(a)
    baseline_edges={tuple(sorted((a,b))) for a in baseline_graph for b in baseline_graph[a] if a<b}
    ids,g,aff,strength,component,edges,diag=build_graph([2016],out,fp,save=False)
    actual_edges={tuple(sorted((ids[a],ids[b]))) for a,b in edges}
    edge_parity=actual_edges==baseline_edges
    result.update(nodes=len(ids),edges=len(edges),exact_edge_set_match=edge_parity,
       exact_node_set_match=set(ids)==set(baseline_graph),baseline_unchanged=sha(PRESERVED)==baseline_hash,
       universe_path=str(universe_path),universe_sha256=sha(universe_path),resources=resource())
    passed=edge_parity and len(ids)==43414 and len(edges)==7135 and result['exact_node_set_match'] and result['baseline_unchanged']
    result['status']='PASS_EXACT_2016_INPUT_AND_GRAPH_PARITY' if passed else 'FAIL_GRAPH_PARITY_ABORT_TEMPORAL'
    write_json(out/'PARITY_RECEIPT.json',result)
    if not passed:raise ValueError('2016 graph parity failed')
    print('2016 parity PASS: 297978 incidence rows, 43414 nodes, 7135 edges; exact sets match',flush=True)
    return result


def validate_core_frame(frame):
    noniso=frame.degree>0;positive=frame.P>0
    err=(frame[[f'js{j}' for j in range(1,8)]].sum(axis=1,min_count=1)-frame.constraint).abs()
    js_error=float(err.max()) if noniso.any() else 0.
    analytic=(frame.loc[noniso,'effective_size']-(1+2*frame.loc[noniso,'P']/frame.loc[noniso,'degree'])).abs()
    es_error=float(analytic.max()) if noniso.any() else 0.
    q_error=float((frame.loc[positive,'Q']-frame.loc[positive,'PQ']/frame.loc[positive,'P']).abs().max()) if positive.any() else 0.
    passed=(js_error<1e-9 and es_error<1e-9 and q_error<1e-12 and
        frame.loc[~noniso,'constraint'].isna().all() and frame.loc[~noniso,'effective_size'].isna().all() and
        frame.loc[~positive,'Q'].isna().all() and (frame.loc[~positive,'PQ']==0).all() and
        (frame.loc[~positive,'P']==0).all())
    return dict(status='PASS_SAVED_CORE_IDENTITIES_AND_DOMAINS' if passed else 'FAIL',
                js_max_error=js_error,ES_P_max_error=es_error,Q_max_error=q_error)


def run_window(label,years,kind):
    started=time.perf_counter();out=ROOT/'windows'/label;out.mkdir(parents=True,exist_ok=True)
    fp=input_fingerprint(years)
    done_path=out/'EXECUTION_RECEIPT.json'
    if done_path.exists():
        old=json.loads(done_path.read_text())
        old_fp=json.loads((out/'INPUT_FINGERPRINT.json').read_text())
        compatible=old.get('fingerprint_sha256')==fp['fingerprint_sha256'] or io_compatible_fingerprints(old_fp,fp)
        if old.get('status')=='COMPLETE_ACCEPTED_CORE_ONLY' and compatible:
            if sha(out/'NODE_LEVEL_CORE.parquet')!=old['node_parquet_sha256']:raise ValueError('Completed node file hash mismatch')
            if old.get('fingerprint_sha256')!=fp['fingerprint_sha256']:
                write_json(out/'LOGGING_ONLY_REUSE_RECEIPT.json',dict(status='REUSE_COMPLETED_WINDOW_UNCHANGED',
                    original_fingerprint=old_fp,current_fingerprint=fp,
                    reason='IO-only progress update; identical accepted parent score, input partitions, gate and protocol'))
            print('reuse '+label,flush=True);return old
        raise ValueError('Existing completed window fingerprint differs; preserve and inspect')
    saved_fp=out/'INPUT_FINGERPRINT.json'
    allowed_checkpoint_fingerprints={fp['fingerprint_sha256']}
    if saved_fp.exists():
        old_fp=json.loads(saved_fp.read_text())
        if old_fp['fingerprint_sha256']!=fp['fingerprint_sha256']:
            if not io_compatible_fingerprints(old_fp,fp):
                raise ValueError('Partial checkpoint fingerprint mismatch; preserve failed attempt')
            allowed_checkpoint_fingerprints.add(old_fp['fingerprint_sha256'])
            write_json(out/'RESUME_IO_ONLY_IMPLEMENTATION_TRANSITION.json',dict(
                reason='Retry transient Windows sharing violations when atomically replacing progress JSON; parent score and inputs unchanged',
                old_fingerprint=old_fp,new_fingerprint=fp,score_checkpoints_reused_after_hash_checks=True))
    write_json(saved_fp,fp)
    ids,g,aff,strength,component,edges,diag=build_graph(years,out,fp)
    order=sorted(range(len(ids)),key=lambda i:ids[i])
    profile=[]
    candidates=sorted(order,key=lambda i:(-len(g[i]),ids[i]))[:5]
    for i in candidates:
        progress('high_degree_profile_start',window=label,node_id=ids[i],degree=len(g[i]),truncation=False)
        before=time.perf_counter();s=parent.score(g,i);elapsed=time.perf_counter()-before
        profile.append(dict(node_id=ids[i],degree=len(g[i]),potential_alter_pairs=math.comb(len(g[i]),2),
                            elapsed_seconds=elapsed,profile_only_not_substitute=True))
        progress('high_degree_profile',window=label,node_id=ids[i],degree=len(g[i]),elapsed_seconds=elapsed)
    write_json(out/'HIGH_DEGREE_PROFILE.json',dict(status='COMPLETE_FULL_PARENT_SCORE_PROFILE',nodes=profile,
                  truncation=False,sampling_substitution=False))
    checkpoint_dir=out/'score_parts';checkpoint_dir.mkdir(exist_ok=True)
    completed=0;chunk=[];part_number=0;last_progress=time.perf_counter();times=[]
    for start in range(0,len(order),1000):
        end=min(start+1000,len(order));part=checkpoint_dir/f'part-{part_number:05d}.parquet';receipt=part.with_suffix('.json')
        if part.exists() and receipt.exists():
            r=json.loads(receipt.read_text())
            if r['fingerprint_sha256'] not in allowed_checkpoint_fingerprints or r['sha256']!=sha(part) or r['start']!=start or r['end']!=end:
                raise ValueError('Node checkpoint hash/order mismatch')
            completed=end;part_number+=1;continue
        rows=[]
        for position in range(start,end):
            i=order[position];before=time.perf_counter();s=parent.score(g,i);elapsed=time.perf_counter()-before
            if len(g[i])>=100 or elapsed>=.05:
                times.append(dict(node_id=ids[i],degree=len(g[i]),elapsed_seconds=elapsed))
            rows.append(dict(node_id=ids[i],window=label,window_kind=kind,start_year=years[0],end_year=years[-1],
                observed=True,membership_count=aff[i],strength=strength[i],component=int(component[i]),
                **s,constraint_valid=s['degree']>0,effective_size_valid=s['degree']>0,
                JS7_valid=s['degree']>0,P_valid=True,PQ_valid=True,Q_valid=s['P']>0,
                isolate=s['degree']==0,absence_status='OBSERVED',
                constraint_missing_reason='isolate' if s['degree']==0 else '',
                Q_missing_reason='P_zero' if s['P']==0 else ''))
            if time.perf_counter()-last_progress>=20:
                progress('scoring_exact_core',window=label,nodes_scored=position+1,nodes_total=len(ids),
                         current_degree=len(g[i]),current_node_elapsed_seconds=elapsed)
                print(f'{label} exact score {position+1}/{len(ids)} degree={len(g[i])}',flush=True)
                last_progress=time.perf_counter()
        pd.DataFrame(rows).to_parquet(part,index=False)
        write_json(receipt,dict(status='COMPLETE_SCORE_CHUNK',start=start,end=end,rows=end-start,
                               sha256=sha(part),fingerprint_sha256=fp['fingerprint_sha256']))
        completed=end;part_number+=1
        progress('score_checkpoint',window=label,nodes_scored=completed,nodes_total=len(ids))
    # Stream checkpoints into one parquet without loading an entire decade graph table.
    writer=None
    for part in sorted(checkpoint_dir.glob('*.parquet')):
        tab=pq.ParquetFile(part).read(use_threads=False)
        # pandas may infer null type for all-missing early chunks; unify to explicit core schema below.
        frame=tab.to_pandas(use_threads=False)
        for field in ['PQ','Q','ego_betweenness','constraint','effective_size','efficiency','closure','hierarchy','redundancy']+[f'js{j}' for j in range(1,8)]:
            frame[field]=pd.to_numeric(frame[field],errors='raise').astype(float)
        tab=pa.Table.from_pandas(frame,preserve_index=False)
        if writer is None:writer=pq.ParquetWriter(out/'NODE_LEVEL_CORE.parquet.tmp',tab.schema,compression='zstd')
        writer.write_table(tab)
    if writer:writer.close()
    (out/'NODE_LEVEL_CORE.parquet.tmp').replace(out/'NODE_LEVEL_CORE.parquet')
    result=pd.read_parquet(out/'NODE_LEVEL_CORE.parquet')
    checks=validate_core_frame(result)
    if checks['status']=='FAIL':raise ValueError('Saved node identities/domains failed')
    if label=='year_2016':
        baseline=pd.read_parquet(REV/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet')
        matched=result.merge(baseline,on='node_id',suffixes=('_actual','_baseline'),validate='one_to_one')
        errors={}
        for field in ['degree','P','PQ','PQ_exclusive','Q','ego_betweenness','constraint','effective_size','efficiency']+[f'js{j}' for j in range(1,8)]:
            a=matched[field+'_actual'].to_numpy(float);b=matched[field+'_baseline'].to_numpy(float)
            if not np.array_equal(np.isnan(a),np.isnan(b)) or not np.allclose(a,b,atol=1e-9,rtol=1e-9,equal_nan=True):
                raise ValueError('2016 saved parent output parity failed: '+field)
            good=np.isfinite(a)&np.isfinite(b);errors[field]=float(np.max(np.abs(a[good]-b[good]))) if good.any() else 0.
        write_json(out/'PARENT_2016_METRIC_PARITY.json',dict(status='PASS_ALL_NODE_PARENT_OUTPUT_PARITY',n=len(matched),max_errors=errors))
    pd.DataFrame(times,columns=['node_id','degree','elapsed_seconds']).to_csv(out/'EXPENSIVE_NODE_TIMINGS.csv',index=False)
    resource()
    for item in fp['partitions']:
        if sha(item['path'])!=item['sha256']:raise ValueError('Input partition changed during window')
    if sha(PARENT_CODE)!=fp['parent_code_sha256']:raise ValueError('Parent code changed during window')
    receipt=dict(status='COMPLETE_ACCEPTED_CORE_ONLY',window=label,window_kind=kind,years=years,
        fingerprint_sha256=fp['fingerprint_sha256'],parent_code_sha256=fp['parent_code_sha256'],
        diagnostics=diag,P_positive=int((result.P>0).sum()),valid_Q=int(result.Q_valid.sum()),
        node_parquet_sha256=sha(out/'NODE_LEVEL_CORE.parquet'),incidence_sha256=sha(out/'INCIDENCE.parquet'),
        projection_sha256=sha(out/'PROJECTION_EDGES.parquet'),component_sha256=sha(out/'COMPONENT_COUNTS.parquet'),
        validation=checks,elapsed_seconds=time.perf_counter()-started,resources=resource(),
        global_BC_status='NOT_COMPUTED_BY_SCOPE',official_release_status='UNVERIFIED',
        disambiguation_status='CURRENT_RETROSPECTIVE_NOT_AS_OF_YEAR',full_benchmark_status='NOT_ACCEPTED')
    write_json(done_path,receipt)
    print(f'COMPLETE {label}: n={len(ids)} edges={len(edges)} max_degree={diag["max_degree"]} sec={receipt["elapsed_seconds"]:.2f}',flush=True)
    del result,g,edges,ids,aff,strength,component
    gc.collect();pa.default_memory_pool().release_unused()
    return receipt


def windows():
    items=[(f'year_{y}',[y],'yearly') for y in range(2016,2026)]
    items += [('pooled_2016_2025',list(range(2016,2026)),'pooled')]
    items += [(f'rolling3_{y}_{y+2}',list(range(y,y+3)),'rolling3') for y in range(2016,2024)]
    items += [(f'rolling5_{y}_{y+4}',list(range(y,y+5)),'rolling5') for y in range(2016,2022)]
    return items


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--parity-only',action='store_true')
    args=parser.parse_args()
    ROOT.mkdir(exist_ok=True)
    started=time.perf_counter()
    try:
        parity=verify_2016()
        if args.parity_only:return
        receipts=[]
        for label,years,kind in windows():
            progress('starting_window',window=label,completed_windows=len(receipts),total_windows=25)
            receipts.append(run_window(label,years,kind))
            write_json(ROOT/'WINDOW_CHECKPOINT.json',dict(status='RUNNING' if len(receipts)<25 else 'CORE_WINDOWS_COMPLETE',
                       completed_windows=[r['window'] for r in receipts],total_windows=25,resources=resource()))
        write_json(ROOT/'CORE_EXECUTION_RECEIPT.json',dict(status='COMPLETE_25_ACCEPTED_CORE_WINDOWS',
           windows=receipts,elapsed_seconds=time.perf_counter()-started,resources=resource(),
           parity_2016_status=parity['status'],global_BC_status='NOT_COMPUTED_BY_SCOPE',
           full_benchmark_status='NOT_ACCEPTED_OTHER_LAYERS_AND_FAMILIES_MISSING'))
    except Exception as exc:
        failure=dict(status='FAILED_PRESERVED_FOR_RESUME',error_type=type(exc).__name__,error=str(exc),
                     traceback=traceback.format_exc(),utc=datetime.now(timezone.utc).isoformat(),resources=resource())
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        write_json(ROOT/'failures'/f'{stamp}.json',failure)
        write_json(ROOT/'LATEST_FAILURE_RECEIPT.json',failure)
        raise


if __name__=='__main__':main()
