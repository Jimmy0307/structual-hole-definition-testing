"""Verify saved empirical outputs without another metric/bootstrap execution."""
import itertools
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import run_comparison as m


def main():
    out=m.ROOT/'results'
    cfg=json.loads((m.ROOT/'config.assignee_2016.json').read_text())
    summary=json.loads((out/'report.json').read_text())
    checks=[]
    def check(name,ok,**evidence):
        checks.append(dict(check=name,status='PASS' if bool(ok) else 'FAIL',**evidence))
        if not ok:
            m.write_json(out/'EMPIRICAL_SELFTEST.json',dict(status='FAIL',checks=checks))
            raise AssertionError(name)
    check('completed_empirical_status',summary['status']=='COMPLETE_DESCRIPTIVE')
    prov=json.loads((out/'input_provenance.json').read_text())
    check('all_source_and_protocol_hashes_unchanged',
          all(r['unchanged'] and m.digest(r['path'])==r['sha256_before'] for r in prov),n_inputs=len(prov))
    check('point_files_preserved_during_bootstrap',summary['point_outputs_unchanged_during_bootstrap'])
    df=pd.read_parquet(cfg['source'])
    for extra in cfg['supplementary_sources']:
        s=pd.read_parquet(extra['path'])
        df=df.merge(s[['node_id']+extra['columns']],on='node_id',validate='one_to_one',how='left',sort=False)
    pairs=df.degree*(df.degree-1)/2
    df['P_per_alter_pair']=df.P.div(pairs.where(pairs>0))
    df['PQ_per_alter_pair']=df.PQ.div(pairs.where(pairs>0))
    check('expected_universe_and_unique_ids',len(df)==43414 and df.node_id.nunique()==43414)
    check('domain_missingness_preserved',
          df.loc[df.degree==0,'effective_size'].isna().all() and
          (df.loc[df.degree==0,'effective_size_native']==0).all() and
          df.loc[df.P==0,'Q'].isna().all() and
          df.loc[df.degree<2,'RSH_normalized_by_alter_pairs'].isna().all())
    populations={'all':df,'nonisolates':df[df.degree>0],
                 'degree_ge_2':df[df.degree>=2],'P_positive':df[df.P>0]}
    component_sizes=df.groupby('component').size()
    largest=component_sizes[component_sizes==component_sizes.max()].index
    fullpops={**populations,'largest_components':df[df.component.isin(largest)],
              'outside_largest_nonisolates':df[(~df.component.isin(largest))&(df.degree>0)]}
    denom=pd.read_csv(out/'population_denominators.csv')
    check('required_population_counts',
          [len(v) for v in populations.values()]==[43414,6153,2333,1284])
    check('complete_case_restriction_explicit',
          (denom[denom.population.isin(populations)].n_common_all_metrics==1284).all())
    corr=pd.read_csv(out/'population_correlations.csv')
    check('all_pair_methods_denominator_modes_present',
          len(corr)==6*math.comb(len(cfg['metrics']),2)*3*2)
    def direct_pearson(x,y):
        x=np.asarray(x,dtype=np.longdouble);y=np.asarray(y,dtype=np.longdouble)
        x=x-x.mean();y=y-y.mean()
        return float(np.sum(x*y)/np.sqrt(np.sum(x*x)*np.sum(y*y)))
    errors=[]
    for pop in populations:
        f=populations[pop]
        for a,b in [('efficiency','P'),('efficiency','Q'),('P','ego_betweenness'),
                    ('effective_size','effective_size_native'),('constraint','ISH_degree_weighted_constraint')]:
            for mode in ['pairwise_finite_primary','common_all_metrics_sensitivity']:
                fields=list(cfg['metrics']) if mode=='common_all_metrics_sensitivity' else [a,b]
                v=f.loc[np.isfinite(f[fields].to_numpy(float)).all(axis=1),[a,b]]
                for method in ['pearson','spearman']:
                    row=corr[(corr.population==pop)&(corr.metric_a==a)&(corr.metric_b==b)&
                             (corr.denominator_mode==mode)&(corr.method==method)].iloc[0]
                    vx,vy=v[a],v[b]
                    if method=='spearman':
                        vx,vy=vx.rank(method='average'),vy.rank(method='average')
                    expected=direct_pearson(vx,vy)
                    errors.append(abs(expected-row.coefficient))
                    if row.n_valid!=len(v):
                        raise AssertionError('Independent pair denominator mismatch')
    check('direct_arithmetic_pearson_and_average_rank_spearman',max(errors)<1e-12,
          compared_coefficients=len(errors),max_absolute_error=max(errors))
    within=pd.read_csv(out/'within_component_correlations.csv')
    kendall_checks=[]
    for a,b in [('efficiency','P'),('P','ego_betweenness'),('effective_size','effective_size_native')]:
        for cid,f in df.groupby('component',sort=True):
            if not 3<=len(f)<=50:
                continue
            f=f.loc[np.isfinite(f[[a,b]].to_numpy(float)).all(axis=1)]
            if len(f)<3 or f[a].nunique()<2 or f[b].nunique()<2:
                continue
            x,y=f[a].to_numpy(),f[b].to_numpy()
            concordant=discordant=tx=ty=0
            for i,j in itertools.combinations(range(len(f)),2):
                sx=int(np.sign(x[i]-x[j]));sy=int(np.sign(y[i]-y[j]))
                concordant+=sx*sy>0;discordant+=sx*sy<0
                tx+=sx==0;ty+=sy==0
            total=math.comb(len(f),2)
            tau=(concordant-discordant)/math.sqrt((total-tx)*(total-ty))
            row=within[(within.population.astype(str)==str(cid))&(within.metric_a==a)&(within.metric_b==b)&
                       (within.denominator_mode=='pairwise_finite_primary')&(within.method=='kendall_tau_b')].iloc[0]
            kendall_checks.append(dict(component=int(cid),a=a,b=b,n=len(f),concordant=concordant,
                 discordant=discordant,ties_x=tx,ties_y=ty,absolute_error=abs(tau-row.coefficient)))
            break
    check('bounded_independent_kendall_tau_b_with_ties',
          len(kendall_checks)==3 and max(r['absolute_error'] for r in kendall_checks)<1e-12,
          comparisons=kendall_checks)
    top=pd.read_csv(out/'tie_aware_top_overlap.csv')
    selected=top.sample(n=96,random_state=20261203)
    for row in selected.itertuples():
        f=fullpops[row.population]
        cols=list(cfg['metrics']) if row.denominator_mode=='common_all_metrics_sensitivity' else [row.metric_a,row.metric_b]
        f=f.loc[np.isfinite(f[cols].to_numpy(float)).all(axis=1)]
        x=f[row.metric_a].to_numpy()*(1 if cfg['metrics'][row.metric_a]=='higher' else -1)
        y=f[row.metric_b].to_numpy()*(1 if cfg['metrics'][row.metric_b]=='higher' else -1)
        k=max(1,math.ceil(row.fraction*len(f)))
        ix=x>=np.sort(x)[-k];iy=y>=np.sort(y)[-k]
        if not (row.n==len(f) and row.k==k and row.a_inclusive_n==ix.sum() and row.b_inclusive_n==iy.sum()
                and row.inclusive_intersection==(ix&iy).sum() and row.inclusive_union==(ix|iy).sum()):
            raise AssertionError('Inclusive top-set direct check failed')
    check('independent_sort_boundary_tie_checks',True,n_sampled_rows=96)
    covariance=pd.read_csv(out/'covariance_7x7.csv')
    ident=pd.read_csv(out/'var_C_identity.csv')
    max_cov_error=0.
    matrices={}
    for name,f in populations.items():
        terms=cfg['terms']
        v=f.loc[np.isfinite(f[terms+['constraint']].to_numpy(float)).all(axis=1)]
        z=v[terms].to_numpy(float);centered=z-z.mean(axis=0)
        direct=centered.T@centered/(len(z)-1)
        saved=covariance[covariance.population==name].pivot(index='term_a',columns='term_b',values='covariance').loc[terms,terms]
        max_cov_error=max(max_cov_error,float(np.max(np.abs(saved.to_numpy()-direct))))
        saved.to_csv(out/('covariance_7x7_'+name+'.csv'))
        matrices[name]=dict(terms=terms,n_valid=len(z),covariance=saved.to_numpy().tolist(),ddof=1)
    check('independent_centered_dot_product_covariance',max_cov_error<1e-12,max_absolute_error=max_cov_error)
    check('four_variance_and_attribution_identities',
          (ident.status=='PASS').all() and ident.covariance_attribution_sum_pass.all())
    m.write_json(out/'covariance_matrices.json',matrices)
    reversal=pd.read_csv(out/'rank_reversal_examples.csv')
    examples=reversal[reversal.status=='SELECTED_STRICT_REVERSAL_EXAMPLE']
    delta_a=(examples.node_i_a_value-examples.node_j_a_value).to_numpy()
    delta_b=(examples.node_i_b_value-examples.node_j_b_value).to_numpy()
    sign_a=examples.rank_direction_a.map({'higher':1,'lower':-1}).to_numpy()
    sign_b=examples.rank_direction_b.map({'higher':1,'lower':-1}).to_numpy()
    check('selected_examples_have_strict_nontrivial_reversals',
          ((delta_a*sign_a)*(delta_b*sign_b)<0).all() and
          (np.abs(delta_a)>1e-10).all() and (np.abs(delta_b)>1e-10).all(),
          selected_examples=len(examples),same_degree_examples=int(examples.same_degree.sum()))
    ci=pd.read_csv(out/'component_bootstrap_CIs.csv')
    check('all_saved_estimands_have_200_attempts',(ci.attempted_draws==200).all(),n_estimands=len(ci))
    rng=np.random.default_rng(20261203)
    rng_receipts=[]
    ci_error=0.
    for name,f in populations.items():
        with np.load(out/'checkpoints'/(name+'.npz'),allow_pickle=False) as s:
            keys=json.loads(str(s['keys'].item()));draws=s['draws'];node_counts=s['node_counts']
            saved_state=json.loads(str(s['rng_state'].item()))
            if draws.shape!=(200,len(keys)):
                raise AssertionError('Draw matrix incomplete')
        groups=[np.array(v) for v in f.groupby('component',sort=True).indices.values()]
        first=rng.integers(0,len(groups),size=len(groups))
        first_idx=np.concatenate([groups[i] for i in first])
        keyindex=keys.index(['finite_metric_mean','P','',''])
        if not np.isclose(f.iloc[first_idx].P.mean(),draws[0,keyindex],rtol=1e-12,atol=1e-12):
            raise AssertionError('First bootstrap mean mismatch')
        # Replay only component IDs, not another metric/bootstrap analysis.
        for draw in range(1,200):
            rng.integers(0,len(groups),size=len(groups))
        state_equal=rng.bit_generator.state==saved_state
        rng_receipts.append(dict(population=name,n_components=len(groups),draws=200,
                                 end_rng_state_matches=state_equal,first_draw_P_mean_matches=True))
        subset=ci[ci.population==name].fillna({'metric_a':'','metric_b':'','method':''})
        rows={(r.estimand,r.metric_a,r.metric_b,r.method):r for r in subset.itertuples()}
        for j,key in enumerate(keys):
            row=rows[tuple(key)]
            valid=draws[np.isfinite(draws[:,j]),j]
            if row.finite_draws!=len(valid) or row.resampled_nodes_min!=node_counts.min() or row.resampled_nodes_max!=node_counts.max():
                raise AssertionError('Saved draw count mismatch')
            if len(valid):
                lo,hi=np.quantile(valid,[.025,.975])
                ci_error=max(ci_error,abs(lo-row.ci_low),abs(hi-row.ci_high))
    check('seed_and_population_order_replay_without_metric_rerun',all(r['end_rng_state_matches'] for r in rng_receipts),populations=rng_receipts)
    check('all_intervals_and_finite_draw_counts_reconstructed',ci_error<1e-9,max_absolute_error=ci_error)
    report=dict(status='PASS_EMPIRICAL_SAVED_OUTPUT_SELFTEST',checks=checks,
                n_checks=len(checks),original_JS_convention_status='NOT_CHECKED',
                no_new_bootstrap_executed=True,seed=20261203,
                implementation_sha256=m.digest(Path(m.__file__)),selftest_sha256=m.digest(Path(__file__)),
                source_provenance=prov,completed_utc=datetime.now(timezone.utc).isoformat())
    m.write_json(out/'EMPIRICAL_SELFTEST.json',report)
    pd.DataFrame([dict(check=r['check'],status=r['status']) for r in checks]).to_csv(out/'EMPIRICAL_SELFTEST.csv',index=False)
    receipts=[]
    for name,path in [('population_correlations','population_correlations.csv'),
                      ('degree_strata','degree_strata_correlations.csv'),('component_correlations','within_component_correlations.csv'),
                      ('inclusive_top_overlap','tie_aware_top_overlap.csv'),('rank_reversal_examples','rank_reversal_examples.csv'),
                      ('covariance_7x7','covariance_7x7.csv'),('covariance_attribution','covariance_attribution.csv'),
                      ('Var_C_identity','var_C_identity.csv'),('component_bootstrap','component_bootstrap_CIs.csv')]:
        receipts.append(dict(analysis=name,status='COMPLETE_DESCRIPTIVE',file=path))
    pd.DataFrame(receipts).to_csv(out/'analysis_status.csv',index=False)
    final=dict(summary,empirical_selftest_status=report['status'],empirical_selftest_checks=len(checks),
               finalization_status='COMPLETE_NO_SCOPE_EXPANSION',normalized_constraint_EB20_status='DEFERRED_TO_PARENT_NOT_ADDED',
               bootstrap_partial_draw_estimands=int((ci.finite_draws<200).sum()),
               rank_reversal_selected_examples=len(examples),rank_reversal_same_degree_examples=int(examples.same_degree.sum()),
               no_new_bootstrap_in_selftest=True)
    m.write_json(out/'FINAL_REPORT.json',final)
    m.write_json(m.ROOT/'REPRODUCIBILITY_RECEIPT.json',report)
    manifest=[]
    for path in sorted(m.ROOT.rglob('*')):
        if path.is_file() and path.name!='ARTIFACT_MANIFEST.json' and '__pycache__' not in path.parts:
            manifest.append(dict(path=str(path.relative_to(m.ROOT)),bytes=path.stat().st_size,sha256=m.digest(path)))
    m.write_json(m.ROOT/'ARTIFACT_MANIFEST.json',dict(status='COMPLETE',files=manifest))
    print(json.dumps(m.clean(dict(status=report['status'],n_checks=len(checks),max_direct_correlation_error=max(errors),
          max_covariance_error=max_cov_error,max_CI_error=ci_error,rank_reversal_examples=len(examples),
          partial_undefined_draw_estimands=int((ci.finite_draws<200).sum()))),indent=2))


if __name__=='__main__':
    main()
