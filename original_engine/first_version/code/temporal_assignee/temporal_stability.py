"""Observed/intersection/union temporal descriptions; no global BC or inference."""
import run_temporal_core as c
import gc
import json
import math
import time
import warnings
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import stats

ROOT=c.ROOT
METRICS=['degree','strength','membership_count','P','PQ','PQ_exclusive','Q','constraint',
         'effective_size','efficiency','ego_betweenness']
FLAGS=['isolate','P_valid','PQ_valid','Q_valid','constraint_valid','effective_size_valid','JS7_valid']
NODE_COLS=['node_id','degree','strength','membership_count','P','PQ','Q']+FLAGS


def load(label,columns=None):
    path=ROOT/'windows'/label
    receipt=json.loads((path/'EXECUTION_RECEIPT.json').read_text())
    if receipt['status']!='COMPLETE_ACCEPTED_CORE_ONLY':raise ValueError('Not a completed core output')
    parquet=path/'NODE_LEVEL_CORE.parquet'
    if c.sha(parquet)!=receipt['node_parquet_sha256']:raise ValueError('Node parquet hash mismatch')
    return pq.ParquetFile(parquet).read(columns=columns,use_threads=False).to_pandas(use_threads=False)


def make_cohorts():
    first={};last={};mask={}
    for year in range(2016,2026):
        f=load(f'year_{year}',['node_id'])
        for node in f.node_id:
            first.setdefault(node,year);last[node]=year;mask[node]=mask.get(node,0)|(1<<(year-2016))
    frame=pd.DataFrame([dict(node_id=node,first_observed_year=first[node],last_observed_year=last[node],
        years_observed=mask[node].bit_count(),observed_year_bitmask=mask[node],
        first_observed_left_censored_2016=first[node]==2016,last_observed_right_censored_2025=last[node]==2025)
        for node in sorted(first)])
    frame.to_parquet(ROOT/'OBSERVED_ASSIGNEE_COHORTS.parquet',index=False)
    pooled=set(load('pooled_2016_2025',['node_id']).node_id)
    if pooled!=set(first):raise ValueError('Pooled node universe differs from union of yearly observations')
    return frame


def make_union_panel(cohorts):
    fields=[pa.field('node_id',pa.string()),pa.field('window',pa.string()),pa.field('window_kind',pa.string()),
       pa.field('start_year',pa.int16()),pa.field('end_year',pa.int16()),
       pa.field('first_observed_year',pa.int16()),pa.field('last_observed_year',pa.int16()),
       pa.field('observed',pa.bool_()),pa.field('absent_from_window',pa.bool_()),
       pa.field('state',pa.string())]
    fields += [pa.field(k,pa.int64()) for k in ['degree','strength','membership_count','P']]
    fields += [pa.field('PQ',pa.float64()),pa.field('Q',pa.float64())]+[pa.field(k,pa.bool_()) for k in FLAGS]
    fields += [pa.field('Q_missing_reason',pa.string()),pa.field('constraint_missing_reason',pa.string())]
    schema=pa.schema(fields)
    dest=ROOT/'UNION_NODE_WINDOW_FLAGS.parquet';tmp=dest.with_suffix('.parquet.tmp')
    summaries=[]
    with pq.ParquetWriter(tmp,schema,compression='zstd') as writer:
        for label,years,kind in c.windows():
            f=load(label,NODE_COLS)
            merged=cohorts[['node_id','first_observed_year','last_observed_year']].merge(f,on='node_id',how='left',validate='one_to_one',indicator=True)
            observed=merged['_merge']=='both'
            merged['observed']=observed;merged['absent_from_window']=~observed
            merged['state']=np.where(~observed,'ABSENT_FROM_WINDOW',np.where(merged.degree==0,'OBSERVED_ISOLATE','OBSERVED_NONISOLATE'))
            merged['Q_missing_reason']=np.where(~observed,'absent',np.where(merged.P==0,'P_zero',''))
            merged['constraint_missing_reason']=np.where(~observed,'absent',np.where(merged.degree==0,'isolate',''))
            merged['window']=label;merged['window_kind']=kind;merged['start_year']=years[0];merged['end_year']=years[-1]
            for field in ['degree','strength','membership_count','P']:merged[field]=merged[field].astype('Int64')
            for field in FLAGS:merged[field]=merged[field].astype('boolean')
            table=pa.Table.from_pandas(merged[schema.names],schema=schema,preserve_index=False)
            writer.write_table(table)
            summaries.append(dict(window=label,universe_nodes=len(cohorts),observed_nodes=int(observed.sum()),
                absent_nodes=int((~observed).sum()),observed_isolates=int((observed&(merged.degree==0)).sum()),
                observed_nonisolates=int((observed&(merged.degree>0)).sum()),valid_Q=int((observed&(merged.P>0)).sum())))
            c.progress('writing_union_panel',window=label,rows=len(merged))
            del merged,f,table;gc.collect()
    tmp.replace(dest)
    pd.DataFrame(summaries).to_csv(ROOT/'UNION_POPULATION_COUNTS.csv',index=False)


def estimate(x,y):
    if len(x)<3:return dict(pearson=np.nan,spearman=np.nan,kendall_tau_b=np.nan,status='INSUFFICIENT_N_LT_3',pearson_status='INSUFFICIENT_N_LT_3')
    if np.ptp(x)==0 or np.ptp(y)==0:return dict(pearson=np.nan,spearman=np.nan,kendall_tau_b=np.nan,status='UNDEFINED_CONSTANT',pearson_status='UNDEFINED_CONSTANT')
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        pearson=float(stats.pearsonr(x,y).statistic)
    return dict(pearson=pearson,spearman=float(stats.spearmanr(x,y).statistic),
        kendall_tau_b=float(stats.kendalltau(x,y,variant='b').statistic),status='OK_DESCRIPTIVE',
        pearson_status='WARN_NEAR_CONSTANT' if caught else 'OK')


def tie_pairs(x):
    _,counts=np.unique(x,return_counts=True)
    return int(np.sum(counts*(counts-1)//2))


def top(x,y,fraction):
    if not len(x):return dict(status='EMPTY_VALID_POPULATION',n_valid=0)
    k=max(1,math.ceil(fraction*len(x)))
    tx=np.partition(x,len(x)-k)[len(x)-k];ty=np.partition(y,len(y)-k)[len(y)-k]
    ix=x>=tx;iy=y>=ty
    return dict(status='OK_DESCRIPTIVE_INCLUSIVE_BOUNDARY',n_valid=len(x),k=k,
        achieved_a=int(ix.sum()),achieved_b=int(iy.sum()),intersection=int((ix&iy).sum()),
        union=int((ix|iy).sum()),jaccard=float((ix&iy).sum()/(ix|iy).sum()),
        cutoff_a=float(tx),cutoff_b=float(ty),boundary_ties_a=int((x==tx).sum()),boundary_ties_b=int((y==ty).sum()))


def transition_pairs():
    result=[(f'year_{a}',f'year_{b}','yearly_all_pairs') for a,b in combinations(range(2016,2026),2)]
    for width in [3,5]:
        for year in range(2016,2026-width):
            result.append((f'rolling{width}_{year}_{year+width-1}',f'rolling{width}_{year+1}_{year+width}',f'rolling{width}_adjacent'))
    result += [(f'year_{year}','pooled_2016_2025','year_vs_pooled_reference') for year in range(2016,2026)]
    return result


def transition(a,b,family,cohorts):
    label=a+'__TO__'+b;out=ROOT/'transitions'/label;out.mkdir(parents=True,exist_ok=True)
    fingerprints=dict(a=c.sha(ROOT/'windows'/a/'NODE_LEVEL_CORE.parquet'),b=c.sha(ROOT/'windows'/b/'NODE_LEVEL_CORE.parquet'),
                      analysis_code_sha256=c.sha(Path(__file__)),cohorts_sha256=c.sha(ROOT/'OBSERVED_ASSIGNEE_COHORTS.parquet'))
    done=out/'EXECUTION_RECEIPT.json'
    if done.exists():
        old=json.loads(done.read_text())
        if old['fingerprints']!=fingerprints:raise ValueError('Temporal transition fingerprint mismatch')
        return old
    started=time.perf_counter()
    wanted=list(dict.fromkeys(['node_id']+METRICS+FLAGS))
    fa=load(a,wanted);fb=load(b,wanted)
    merged=fa.merge(fb,on='node_id',how='outer',validate='one_to_one',suffixes=('_a','_b'),indicator=True)
    merged=merged.merge(cohorts[['node_id','first_observed_year']],on='node_id',validate='one_to_one')
    merged['observed_in_a']=merged['_merge']!='right_only';merged['observed_in_b']=merged['_merge']!='left_only'
    merged['membership_transition']=merged['_merge'].astype(str).map({'both':'COMMON_OBSERVED','left_only':'OBSERVED_EXIT_WITHIN_PAIR','right_only':'OBSERVED_ENTRY_WITHIN_PAIR'})
    membership_columns=['node_id','first_observed_year','observed_in_a','observed_in_b','membership_transition']
    membership_columns += [field+suffix for suffix in ['_a','_b'] for field in ['degree','strength','membership_count','P','PQ','Q']+FLAGS]
    merged[membership_columns].to_parquet(out/'UNION_MEMBERSHIP_FLAGS.parquet',index=False)
    entryexit=[]
    for state,frame in merged.groupby('membership_transition',sort=True):
        side='a' if state=='OBSERVED_EXIT_WITHIN_PAIR' else 'b'
        for year,f in frame.groupby('first_observed_year',sort=True):
            entryexit.append(dict(window_a=a,window_b=b,family=family,transition=state,
                first_observed_year=int(year),nodes=len(f),degree_summary_side=side,
                isolates=int((f['degree_'+side]==0).sum()),nonisolates=int((f['degree_'+side]>0).sum()),
                valid_Q=int((f['P_'+side]>0).sum()),degree_mean=float(f['degree_'+side].mean()),
                interpretation='Observation entry/exit within pair; not entity birth/death'))
    pd.DataFrame(entryexit).to_csv(out/'ENTRY_EXIT_COHORT_COUNTS.csv',index=False)
    common=merged[merged.membership_transition=='COMMON_OBSERVED'].reset_index(drop=True)
    qvalid=(common.P_a.to_numpy()>0)&(common.P_b.to_numpy()>0)&np.isfinite(common.Q_a.to_numpy())&np.isfinite(common.Q_b.to_numpy())
    da=common.degree_a.to_numpy();db=common.degree_b.to_numpy();cohort=common.first_observed_year.to_numpy()
    conditions=[('all_common_observed',np.ones(len(common),bool)),
                ('nonisolates_both',(da>0)&(db>0)),('degree_ge2_both',(da>=2)&(db>=2)),
                ('degree_unchanged',da==db),('degree_changed',da!=db)]
    bins=[('0',0,0),('1',1,1),('2',2,2),('3_4',3,4),('5_9',5,9),('10_19',10,19),('20_49',20,49),('50_plus',50,np.inf)]
    conditions += [('baseline_degree_'+label,(da>=lo)&(da<=hi)) for label,lo,hi in bins]
    conditions += [('first_observed_'+str(y),cohort==y) for y in range(2016,2026)]
    # Degree-bin x cohort intersections are deliberately not multiplied into many tiny cells.
    rows=[];tops=[]
    for metric in METRICS:
        x=common[metric+'_a'].to_numpy(float);y=common[metric+'_b'].to_numpy(float)
        valid=np.isfinite(x)&np.isfinite(y)
        for pop in ['common_ids_pairwise_finite','common_ids_Q_valid_both']:
            base=valid if pop=='common_ids_pairwise_finite' else valid&qvalid
            for condition,mask in conditions:
                good=base&mask;vx,vy=x[good],y[good]
                estimates=estimate(vx,vy)
                row=dict(window_a=a,window_b=b,family=family,metric=metric,population=pop,condition=condition,
                    n_union=len(merged),n_common_ids=len(common),n_condition=int(mask.sum()),n_valid=len(vx),
                    n_Q_valid_both=int((qvalid&mask).sum()),n_unique_a=len(np.unique(vx)),n_unique_b=len(np.unique(vy)),
                    tied_pairs_a=tie_pairs(vx),tied_pairs_b=tie_pairs(vy),**estimates)
                if estimates['status']=='OK_DESCRIPTIVE':
                    direction=-1 if metric=='constraint' else 1
                    rx=stats.rankdata(-direction*vx,method='average');ry=stats.rankdata(-direction*vy,method='average')
                    changes=np.abs(rx-ry)/(len(vx)-1)
                    row.update(mean_abs_rank_percentile_change=float(changes.mean()),
                        median_abs_rank_percentile_change=float(np.median(changes)),
                        p90_abs_rank_percentile_change=float(np.quantile(changes,.9)),
                        ranking_direction='lower_constraint' if metric=='constraint' else 'higher')
                rows.append(row)
            vx,vy=x[base],y[base];direction=-1 if metric=='constraint' else 1
            for fraction in [.01,.05,.10]:
                tops.append(dict(window_a=a,window_b=b,family=family,metric=metric,population=pop,fraction=fraction,
                                 ranking_direction='lower_constraint' if metric=='constraint' else 'higher',
                                 **top(direction*vx,direction*vy,fraction)))
    pd.DataFrame(rows).to_csv(out/'RANK_STABILITY.csv',index=False)
    pd.DataFrame(tops).to_csv(out/'TOP_SET_STABILITY.csv',index=False)
    receipt=dict(status='COMPLETE_DESCRIPTIVE_TRANSITION',window_a=a,window_b=b,family=family,
        fingerprints=fingerprints,n_union=len(merged),n_common_ids=len(common),n_Q_valid_both=int(qvalid.sum()),
        observed_entries=int((merged.membership_transition=='OBSERVED_ENTRY_WITHIN_PAIR').sum()),
        observed_exits=int((merged.membership_transition=='OBSERVED_EXIT_WITHIN_PAIR').sum()),
        stability_rows=len(rows),top_set_rows=len(tops),elapsed_seconds=time.perf_counter()-started,
        resources=c.resource(),overlapping_windows_not_independent=True)
    c.write_json(done,receipt)
    print(f'COMPLETE transition {a} -> {b}: common={len(common)} Qboth={qvalid.sum()}',flush=True)
    return receipt


def main():
    started=time.perf_counter()
    accepted=json.loads((ROOT/'CORE_EXECUTION_RECEIPT.json').read_text())
    if accepted['status']!='COMPLETE_25_ACCEPTED_CORE_WINDOWS':raise ValueError('Core windows not all finalized')
    cohorts=make_cohorts();make_union_panel(cohorts)
    pairs=transition_pairs()
    if len(pairs)!=67:raise ValueError('Transition enumeration mismatch')
    receipts=[]
    for a,b,family in pairs:
        receipts.append(transition(a,b,family,cohorts))
        c.write_json(ROOT/'TEMPORAL_CHECKPOINT.json',dict(status='RUNNING' if len(receipts)<67 else 'COMPLETE',
            completed_transitions=len(receipts),total_transitions=67,latest=receipts[-1],resources=c.resource()))
    for file in ['RANK_STABILITY.csv','TOP_SET_STABILITY.csv','ENTRY_EXIT_COHORT_COUNTS.csv']:
        pieces=[pd.read_csv(ROOT/'transitions'/(a+'__TO__'+b)/file) for a,b,family in pairs]
        pd.concat(pieces,ignore_index=True).to_csv(ROOT/file,index=False)
        del pieces;gc.collect()
    pd.DataFrame([{k:v for k,v in r.items() if not isinstance(v,dict)} for r in receipts]).to_csv(ROOT/'TRANSITION_POPULATIONS.csv',index=False)
    c.write_json(ROOT/'TEMPORAL_EXECUTION_RECEIPT.json',dict(status='COMPLETE_DESCRIPTIVE_TEMPORAL_COMPARISONS',
        transitions=len(receipts),yearly_pairs=45,rolling3_adjacent=7,rolling5_adjacent=5,year_vs_pooled=10,
        union_nodes=len(cohorts),elapsed_seconds=time.perf_counter()-started,resources=c.resource(),
        release_identity='UNVERIFIED',disambiguation='CURRENT_RETROSPECTIVE',
        absence_is_not_isolation=True,entry_exit_is_not_birth_death=True,
        global_BC_status='NOT_COMPUTED_BY_SCOPE',full_benchmark_status='NOT_ACCEPTED'))


if __name__=='__main__':
    try:main()
    except Exception as exc:
        import traceback
        from datetime import datetime,timezone
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        failure=dict(status='FAILED_TEMPORAL_ANALYSIS_PRESERVED_FOR_RESUME',error_type=type(exc).__name__,
                     error=str(exc),traceback=traceback.format_exc())
        c.write_json(ROOT/'failures'/('temporal_'+stamp+'.json'),failure)
        raise
