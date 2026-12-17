"""Independent saved-output checks; does not call parent score or compute BC."""
import run_temporal_core as c
import temporal_stability as temporal
import gc
import json
import math
from collections import Counter
from datetime import datetime,timezone
from itertools import combinations
from pathlib import Path

import networkx as nx
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

ROOT=c.ROOT


def main():
    checks=[];window_rows=[]
    def check(name,ok,**evidence):
        checks.append(dict(check=name,status='PASS' if bool(ok) else 'FAIL',**evidence))
        if not ok:
            c.write_json(ROOT/'SELFTEST_RECEIPT.json',dict(status='FAIL',checks=checks))
            raise AssertionError(name)
    core=json.loads((ROOT/'CORE_EXECUTION_RECEIPT.json').read_text())
    temporal_receipt=json.loads((ROOT/'TEMPORAL_EXECUTION_RECEIPT.json').read_text())
    check('all_25_core_windows_and_67_transitions_complete',
        core['status']=='COMPLETE_25_ACCEPTED_CORE_WINDOWS' and len(core['windows'])==25 and
        temporal_receipt['status']=='COMPLETE_DESCRIPTIVE_TEMPORAL_COMPARISONS' and temporal_receipt['transitions']==67)
    parity=json.loads((ROOT/'parity_2016'/'PARITY_RECEIPT.json').read_text())
    check('exact_2016_incidence_node_edge_parity',parity['status']=='PASS_EXACT_2016_INPUT_AND_GRAPH_PARITY' and
          parity['prepared_unique_rows']==297978 and parity['nodes']==43414 and parity['edges']==7135 and
          parity['missing_pairs']==0 and parity['extra_pairs']==0)
    baseline=pd.read_csv(c.PRESERVED,sep='\t',dtype=str,usecols=['patent_id','entity_id'])
    saved_2016=pq.ParquetFile(ROOT/'windows'/'year_2016'/'INCIDENCE.parquet').read(
        columns=['patent_id','entity_id'],use_threads=False).to_pandas(use_threads=False)
    baseline_pairs=set(baseline.itertuples(index=False,name=None))
    saved_pairs=set(saved_2016.itertuples(index=False,name=None))
    check('final_exact_preserved_2016_source_incidence_recheck',
          baseline_pairs==saved_pairs and len(saved_pairs)==297978 and c.sha(c.PRESERVED)==parity['baseline_sha256'])
    del baseline,saved_2016,baseline_pairs,saved_pairs;gc.collect()
    parent_hash=c.sha(c.PARENT_CODE)
    all_parents=True;max_error=0.;sampled_incidence_checks=0
    for label,years,kind in c.windows():
        out=ROOT/'windows'/label
        r=json.loads((out/'EXECUTION_RECEIPT.json').read_text())
        fp=json.loads((out/'INPUT_FINGERPRINT.json').read_text())
        all_parents &= r['parent_code_sha256']==parent_hash
        if c.sha(c.REV/'2016_ASSIGNEE_CORE_ACCEPTANCE.md')!=fp['acceptance_gate_sha256'] or c.sha(c.REV/'PROTOCOL_AMENDMENT.md')!=fp['protocol_amendment_sha256']:
            raise AssertionError('Acceptance gate or protocol changed')
        for record in fp['year_receipts']:
            if c.sha(record['path'])!=record['sha256']:raise AssertionError('Finalized year receipt changed')
        for record in fp['partitions']:
            if c.sha(record['path'])!=record['sha256']:raise AssertionError('Prepared input changed')
        for name,key in [('NODE_LEVEL_CORE.parquet','node_parquet_sha256'),('INCIDENCE.parquet','incidence_sha256'),
                         ('PROJECTION_EDGES.parquet','projection_sha256'),('COMPONENT_COUNTS.parquet','component_sha256')]:
            if c.sha(out/name)!=r[key]:raise AssertionError('Saved artifact hash mismatch')
        f=pq.ParquetFile(out/'NODE_LEVEL_CORE.parquet').read(use_threads=False).to_pandas(use_threads=False)
        edges=pq.ParquetFile(out/'PROJECTION_EDGES.parquet').read(use_threads=False).to_pandas(use_threads=False)
        if f.node_id.duplicated().any() or not f.observed.all():raise AssertionError('Observed-universe ID error')
        deg=Counter();strength=Counter()
        for row in edges.itertuples():
            deg[row.node_u]+=1;deg[row.node_v]+=1
            strength[row.node_u]+=row.shared_patent_count;strength[row.node_v]+=row.shared_patent_count
        independent_degree=f.node_id.map(deg).fillna(0).to_numpy()
        independent_strength=f.node_id.map(strength).fillna(0).to_numpy()
        if not np.array_equal(f.degree.to_numpy(),independent_degree) or not np.array_equal(f.strength.to_numpy(),independent_strength):
            raise AssertionError('Saved projection degree/strength mismatch')
        memberships=Counter();incidence_count=0
        for batch in pq.ParquetFile(out/'INCIDENCE.parquet').iter_batches(batch_size=65536,columns=['entity_id'],use_threads=False):
            memberships.update(batch.column(0).to_pylist());incidence_count+=len(batch)
        if incidence_count!=r['diagnostics']['incidence_rows'] or not np.array_equal(f.membership_count.to_numpy(),f.node_id.map(memberships).to_numpy()):
            raise AssertionError('Incidence membership mismatch')
        # An independent library's components are compared to saved sparse projection.
        G=nx.Graph();G.add_nodes_from(f.node_id);G.add_edges_from(zip(edges.node_u,edges.node_v))
        sizes=sorted([len(component) for component in nx.connected_components(G)],reverse=True)
        component=pq.ParquetFile(out/'COMPONENT_COUNTS.parquet').read(use_threads=False).to_pandas(use_threads=False)
        if sizes!=sorted(component.nodes.tolist(),reverse=True):raise AssertionError('Independent component sizes mismatch')
        js=f[[f'js{j}' for j in range(1,8)]].sum(axis=1,min_count=1)
        js_error=float((js-f.constraint).abs().max())
        max_error=max(max_error,js_error)
        domains=(f.loc[f.degree==0,'constraint'].isna().all() and f.loc[f.degree==0,'effective_size'].isna().all()
            and f.loc[f.P==0,'Q'].isna().all() and (f.loc[f.P==0,'PQ']==0).all()
            and np.array_equal(f.Q_valid.to_numpy(),f.P.to_numpy()>0)
            and np.array_equal(f.JS7_valid.to_numpy(),f.degree.to_numpy()>0)
            and np.array_equal(f.constraint_valid.to_numpy(),f.degree.to_numpy()>0)
            and np.array_equal(f.effective_size_valid.to_numpy(),f.degree.to_numpy()>0)
            and f.P_valid.all() and f.PQ_valid.all()
            and np.isfinite(f.loc[f.degree>0,['constraint','effective_size']].to_numpy()).all()
            and f.loc[f.degree==0,[f'js{j}' for j in range(1,8)]].isna().all().all()
            and np.isfinite(f.loc[f.degree>0,[f'js{j}' for j in range(1,8)]].to_numpy()).all()
            and (f.loc[f.degree==0,'constraint_missing_reason']=='isolate').all()
            and (f.loc[f.P==0,'Q_missing_reason']=='P_zero').all())
        if not domains or js_error>1e-9:raise AssertionError('JS reconstruction/validity mismatch')
        # Degree and membership independently cover every observed node including isolates.
        if set(memberships)!=set(f.node_id):raise AssertionError('Unobserved node or dropped isolate')
        window_rows.append(dict(window=label,window_kind=kind,start_year=years[0],end_year=years[-1],
            nodes=len(f),edges=len(edges),incidence_rows=incidence_count,isolates=int((f.degree==0).sum()),
            nonisolates=int((f.degree>0).sum()),degree_ge2=int((f.degree>=2).sum()),P_positive=int((f.P>0).sum()),
            components=len(component),largest_component=max(sizes),max_degree=int(f.degree.max()),
            max_JS_error=js_error,elapsed_seconds=r['elapsed_seconds'],peak_rss_bytes=r['resources']['peak_rss_bytes']))
        sampled_incidence_checks+=1
        del f,edges,G,component,memberships;gc.collect();c.resource()
    check('parent_code_unchanged_all_windows',all_parents,parent_sha256=parent_hash)
    check('source_and_artifact_hashes_all_windows',True,windows=25)
    check('independent_projection_degree_strength_and_components',True,windows=25)
    check('independent_incidence_memberships_and_observed_isolates',True,windows=sampled_incidence_checks)
    check('all_window_JS7_and_validity_domains',max_error<1e-9,max_JS_error=max_error)
    check('resource_ceiling_and_sequential_workers',
        max(r['resources']['peak_rss_bytes'] for r in core['windows'])<2_000_000_000 and
        all(r['resources']['algorithm_workers']==1 and len(r['resources']['allowed_logical_processors'])<=2 for r in core['windows']) and
        temporal_receipt['resources']['peak_rss_bytes']<2_000_000_000)
    pd.DataFrame(window_rows).to_csv(ROOT/'WINDOW_SUMMARY.csv',index=False)
    counts=pd.read_csv(ROOT/'UNION_POPULATION_COUNTS.csv')
    universe=pq.ParquetFile(ROOT/'OBSERVED_ASSIGNEE_COHORTS.parquet').metadata.num_rows
    panel=pq.ParquetFile(ROOT/'UNION_NODE_WINDOW_FLAGS.parquet')
    check('union_panel_dimensions',panel.metadata.num_rows==universe*25,union_nodes=universe,rows=panel.metadata.num_rows)
    for batch in panel.iter_batches(batch_size=65536,use_threads=False):
        f=batch.to_pandas(use_threads=False);absent=f.absent_from_window
        if not ((f.state=='ABSENT_FROM_WINDOW')==absent).all():raise AssertionError('Absent state mismatch')
        if not f.loc[absent,['degree','strength','membership_count','P','PQ','Q']+temporal.FLAGS].isna().all().all():
            raise AssertionError('Absent node filled with an isolate/zero value')
        observed=~absent
        if not ((f.loc[observed,'state']=='OBSERVED_ISOLATE')==(f.loc[observed,'degree']==0)).all():raise AssertionError('Isolate state mismatch')
        if not (f.loc[absent,'Q_missing_reason']=='absent').all():raise AssertionError('Missing Q absence reason')
    check('all_union_absence_isolate_and_Q_missing_flags',True)
    transition=pd.read_csv(ROOT/'TRANSITION_POPULATIONS.csv')
    if not (transition.n_union==transition.n_common_ids+transition.observed_entries+transition.observed_exits).all():
        raise AssertionError('Transition count reconciliation failed')
    check('intersection_union_entry_exit_reconcile',True,pairs=len(transition))
    stability=pd.read_csv(ROOT/'RANK_STABILITY.csv')
    top=pd.read_csv(ROOT/'TOP_SET_STABILITY.csv')
    check('temporal_population_and_condition_labels',
          set(stability.population)=={'common_ids_pairwise_finite','common_ids_Q_valid_both'} and
          {'degree_unchanged','degree_changed','baseline_degree_1','first_observed_2016'}.issubset(set(stability.condition)))
    # Independent average-rank Pearson on selected actual broad and conditioned rows.
    candidate=stability[(stability.status=='OK_DESCRIPTIVE')&(stability.condition.isin(['all_common_observed','baseline_degree_50_plus']))]
    sampled=candidate.sample(n=min(36,len(candidate)),random_state=20261203)
    cohorts=pq.ParquetFile(ROOT/'OBSERVED_ASSIGNEE_COHORTS.parquet').read(use_threads=False).to_pandas(use_threads=False)
    errors=[];tau_errors=[]
    for row in sampled.itertuples():
        a=temporal.load(row.window_a,['node_id',row.metric]+([] if row.metric=='Q' else ['Q']))
        b=temporal.load(row.window_b,['node_id',row.metric]+([] if row.metric=='Q' else ['Q']))
        if row.condition!='all_common_observed':
            degree=temporal.load(row.window_a,['node_id','degree'])
            a=a.merge(degree,on='node_id',validate='one_to_one') if row.metric!='degree' else a
            a=a[a.degree>=50]
        f=a.merge(b,on='node_id',suffixes=('_a','_b'),validate='one_to_one')
        good=np.isfinite(f[row.metric+'_a'])&np.isfinite(f[row.metric+'_b'])
        if row.population=='common_ids_Q_valid_both':good &= np.isfinite(f.Q_a)&np.isfinite(f.Q_b)
        f=f[good]
        if len(f)!=row.n_valid:raise AssertionError('Independent temporal denominator mismatch')
        x=f[row.metric+'_a'].rank(method='average').to_numpy(dtype=np.longdouble,copy=True)
        y=f[row.metric+'_b'].rank(method='average').to_numpy(dtype=np.longdouble,copy=True)
        x-=x.mean();y-=y.mean();value=float(np.sum(x*y)/np.sqrt(np.sum(x*x)*np.sum(y*y)))
        errors.append(abs(value-row.spearman))
        if 3<=len(f)<=100:
            x=f[row.metric+'_a'].to_numpy();y=f[row.metric+'_b'].to_numpy();num=tx=ty=0
            for i,j in combinations(range(len(f)),2):
                sx=int(np.sign(x[i]-x[j]));sy=int(np.sign(y[i]-y[j]));num+=sx*sy;tx+=sx==0;ty+=sy==0
            total=math.comb(len(f),2);tau=num/math.sqrt((total-tx)*(total-ty));tau_errors.append(abs(tau-row.kendall_tau_b))
    check('independent_temporal_rank_correlations_and_denominators',max(errors)<1e-12,n_checks=len(errors),max_error=max(errors))
    check('independent_small_stratum_Kendall_with_ties',bool(tau_errors) and max(tau_errors)<1e-12,n_checks=len(tau_errors),max_error=max(tau_errors) if tau_errors else None)
    # Top-set arithmetic is checked without invoking the implementation's top function.
    for row in top.sample(n=24,random_state=20261203).itertuples():
        a=temporal.load(row.window_a,['node_id',row.metric]+([] if row.metric=='Q' else ['Q']))
        b=temporal.load(row.window_b,['node_id',row.metric]+([] if row.metric=='Q' else ['Q']))
        f=a.merge(b,on='node_id',suffixes=('_a','_b'),validate='one_to_one')
        good=np.isfinite(f[row.metric+'_a'])&np.isfinite(f[row.metric+'_b'])
        if row.population=='common_ids_Q_valid_both':good &= np.isfinite(f.Q_a)&np.isfinite(f.Q_b)
        f=f[good];direction=-1 if row.metric=='constraint' else 1
        x=direction*f[row.metric+'_a'].to_numpy();y=direction*f[row.metric+'_b'].to_numpy()
        k=max(1,math.ceil(row.fraction*len(f)));ix=x>=np.sort(x)[-k];iy=y>=np.sort(y)[-k]
        if not (len(f)==row.n_valid and k==row.k and ix.sum()==row.achieved_a and iy.sum()==row.achieved_b
                and (ix&iy).sum()==row.intersection and (ix|iy).sum()==row.union):raise AssertionError('Temporal top-set mismatch')
    check('independent_temporal_inclusive_top_boundaries',True,n_checks=24)
    check('no_global_BC_no_full_benchmark_acceptance',all(r['global_BC_status']=='NOT_COMPUTED_BY_SCOPE' and r['full_benchmark_status']=='NOT_ACCEPTED' for r in core['windows']))
    report=dict(status='PASS_TEMPORAL_ASSIGNEE_SAVED_OUTPUT_SELFTEST',checks=checks,n_checks=len(checks),
        core_windows=25,transitions=67,union_nodes=universe,parent_code_sha256=parent_hash,
        core_runner_sha256=c.sha(ROOT/'run_temporal_core.py'),temporal_code_sha256=c.sha(ROOT/'temporal_stability.py'),
        selftest_sha256=c.sha(Path(__file__)),resources=c.resource(),utc=datetime.now(timezone.utc).isoformat(),
        official_release_status='UNVERIFIED',disambiguation_status='CURRENT_RETROSPECTIVE',
        global_BC_status='NOT_COMPUTED_BY_SCOPE',full_benchmark_status='NOT_ACCEPTED_OTHER_LAYERS_AND_FAMILIES_MISSING')
    c.write_json(ROOT/'SELFTEST_RECEIPT.json',report)
    pd.DataFrame([dict(check=x['check'],status=x['status']) for x in checks]).to_csv(ROOT/'SELFTEST_CHECKS.csv',index=False)
    c.write_json(ROOT/'REPRODUCIBILITY_RECEIPT.json',report)
    print(json.dumps(c.clean(dict(status=report['status'],n_checks=len(checks),union_nodes=universe,resources=report['resources'])),indent=2))


if __name__=='__main__':main()
