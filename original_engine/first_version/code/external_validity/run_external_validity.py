"""Frozen exploratory 2016 assignee predictors / 2017 patent output audit."""
import csv, hashlib, importlib.util, io, json, platform, time, warnings, zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow
import pyarrow.dataset as ds

OUT=Path(__file__).resolve().parent
REV=OUT.parent
GRANT=REV/'data_index/GRANT_INDEX.parquet'
RAW=Path(r'C:\NTUST_PAPER\data\patentsview_20261120\g_assignee_disambiguated.tsv.zip')
METRICS=REV/'assignee_2016/NODE_LEVEL_METRIC_COMPARISON.parquet'
CHUNK=500_000
def now(): return datetime.now(timezone.utc).isoformat()
def sha(p):
    with Path(p).open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
def save(n,v):
    p=OUT/n
    assert p.resolve().parent==OUT
    p.write_text(json.dumps(v,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
def clean(x):
    if isinstance(x,dict): return {str(k):clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple)): return [clean(v) for v in x]
    if isinstance(x,(np.integer,)): return int(x)
    if isinstance(x,(np.floating,float)): return float(x) if np.isfinite(x) else None
    if isinstance(x,np.bool_): return bool(x)
    return x
def ids_sha(s): return hashlib.sha256(('\n'.join(s)+'\n').encode()).hexdigest()

def main():
    start=time.perf_counter()
    freeze=json.loads((OUT/'PROTOCOL_FREEZE_RECEIPT.json').read_text())
    assert sha(OUT/'EXTERNAL_PROTOCOL.md')==freeze['sha256']
    sources={str(p):{'sha256':sha(p),'bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in [GRANT,RAW,METRICS,REV/'data_index/GRANT_INDEX_RECEIPT.json',REV/'assignee_2016/EXECUTION_RECEIPT.json']}
    grant_receipt=json.loads((REV/'data_index/GRANT_INDEX_RECEIPT.json').read_text())
    assert sources[str(GRANT)]['sha256']==grant_receipt['sha256']
    receipt={'status':'STARTED','started_utc':now(),'protocol':freeze,'script_sha256':sha(__file__),'sources':sources,'source_provenance':'UNVERIFIED','source_release':'UNVERIFIED','versions':{'python':platform.python_version(),'pandas':pd.__version__,'numpy':np.__version__,'pyarrow':pyarrow.__version__},'chunk_rows':CHUNK,'no_AI_selection':True,'interpretation':'Exploratory supplementary next-year output proxy; no causal or out-of-time prediction claim; original-paper exact operationalization pending.'}
    save('RUN_RECEIPT.json',receipt)
    # No outcome source is read until protocol hash and STARTED receipt are persisted.
    table=ds.dataset(GRANT,format='parquet').to_table(columns=['patent_id','patent_date','year'],filter=(ds.field('year').isin(['2016','2017'])) & (ds.field('patent_type')=='utility') & (ds.field('withdrawn')=='0'))
    grants=table.to_pandas()
    assert grants['year'].equals(grants.patent_date.str[:4])
    assert grants.patent_id.is_unique and grants.patent_id.str.strip().ne('').all()
    year_of=dict(zip(grants.patent_id,grants['year']))
    grant_sets={y:set(grants.loc[grants['year'].eq(y),'patent_id']) for y in ['2016','2017']}
    grant_counts={y:len(s) for y,s in grant_sets.items()}
    del table,grants
    print('ELIGIBLE_GRANTS',json.dumps(grant_counts),flush=True)
    memberships={y:defaultdict(set) for y in ['2016','2017']}
    seen_patents={y:set() for y in ['2016','2017']}
    counts=Counter()
    with zipfile.ZipFile(RAW) as z:
        members=[x for x in z.namelist() if x.endswith('.tsv')]
        assert len(members)==1
        receipt['raw_member']=members[0]
        with z.open(members[0]) as f:
            for no,chunk in enumerate(pd.read_csv(f,sep='\t',usecols=['patent_id','assignee_id'],dtype=str,keep_default_na=False,chunksize=CHUNK),1):
                counts['raw_rows_scanned']+=len(chunk)
                counts['raw_blank_patent_id']+=int(chunk.patent_id.str.strip().eq('').sum())
                years=chunk.patent_id.map(year_of)
                selected=chunk.loc[years.notna()].copy()
                selected['year']=years.loc[selected.index]
                for y in ['2016','2017']:
                    sub=selected.loc[selected['year'].eq(y)]
                    counts[f'eligible_membership_rows_{y}']+=len(sub)
                    blank=sub.assignee_id.str.strip().eq('')
                    counts[f'eligible_blank_assignee_rows_{y}']+=int(blank.sum())
                    for pid,aid in sub.loc[~blank,['patent_id','assignee_id']].itertuples(index=False,name=None):
                        memberships[y][aid].add(pid)
                        seen_patents[y].add(pid)
                if no%10==0: print('SCANNED',counts['raw_rows_scanned'],flush=True)
    for y in ['2016','2017']:
        counts[f'distinct_patent_assignee_pairs_{y}']=sum(len(s) for s in memberships[y].values())
        counts[f'duplicate_eligible_membership_rows_{y}']=counts[f'eligible_membership_rows_{y}']-counts[f'eligible_blank_assignee_rows_{y}']-counts[f'distinct_patent_assignee_pairs_{y}']
        counts[f'eligible_grants_{y}']=grant_counts[y]
        counts[f'eligible_grants_with_nonblank_assignee_{y}']=len(seen_patents[y])
        counts[f'eligible_grants_without_nonblank_assignee_{y}']=len(grant_sets[y]-seen_patents[y])
        counts[f'distinct_assignees_{y}']=len(memberships[y])
    cohort=pd.DataFrame([{'assignee_id':aid,'affiliation_count_2016':len(memberships['2016'][aid]),'patent_count_2017':len(memberships['2017'].get(aid,set()))} for aid in sorted(memberships['2016'])])
    assert cohort.assignee_id.is_unique and cohort.affiliation_count_2016.gt(0).all()
    counts['cohort_assignees']=len(cohort)
    counts['cohort_zero_output_2017']=int(cohort.patent_count_2017.eq(0).sum())
    counts['cohort_positive_output_2017']=int(cohort.patent_count_2017.gt(0).sum())
    counts['cohort_output_patent_assignee_sum_2017']=int(cohort.patent_count_2017.sum())
    counts['eligible_2017_grants_linked_to_2016_cohort']=len(set().union(*(memberships['2017'].get(aid,set()) for aid in cohort.assignee_id)))
    del memberships,year_of,grant_sets,seen_patents
    metrics=pd.read_parquet(METRICS,columns=['node_id','network','window','affiliation_count','degree','strength','constraint','P','Q','PQ'])
    assert metrics.node_id.is_unique
    assert set(metrics.window)=={'2016'} and set(metrics.network)=={'assignee_joint_ownership_proxy_binary'}
    extra=metrics.loc[~metrics.node_id.isin(cohort.assignee_id),['node_id']]
    extra.to_csv(OUT/'METRIC_ONLY_ASSIGNEES.csv',index=False)
    counts['metric_only_assignees']=len(extra)
    metrics=metrics.rename(columns={'node_id':'assignee_id','affiliation_count':'metric_affiliation_count_2016'}).drop(columns=['network','window'])
    data=cohort.merge(metrics,on='assignee_id',how='left',validate='one_to_one',indicator=True)
    counts['cohort_missing_metric_row']=int(data['_merge'].eq('left_only').sum())
    counts['affiliation_count_mismatches']=int((data['_merge'].eq('both') & data.affiliation_count_2016.ne(data.metric_affiliation_count_2016)).sum())
    # Retain raw Q as a diagnostic, but enforce the frozen undefinedness rule for the analysis field.
    data['Q_source_value']=data.Q
    counts['Q_finite_on_P_nonpositive_in_source']=int((data.P.le(0) & np.isfinite(data.Q)).sum())
    data.loc[~data.P.gt(0),'Q']=np.nan
    data['predictor_row_available']=data['_merge'].eq('both')
    data=data.drop(columns=['_merge'])
    for k in ['degree','strength','P','PQ']:
        assert data[k].dropna().ge(0).all(),k
    counts['degree0']=int(data.degree.eq(0).sum())
    counts['degree1']=int(data.degree.eq(1).sum())
    counts['degree_ge2']=int(data.degree.ge(2).sum())
    counts['P_positive']=int(data.P.gt(0).sum())
    for k in ['degree','strength','constraint','P','Q','PQ']:
        counts[f'cohort_nonfinite_{k}']=int((~np.isfinite(data[k])).sum())
    data.to_csv(OUT/'OUTCOMES_2017_BY_2016_ASSIGNEE.csv',index=False,float_format='%.17g')
    pd.DataFrame([{'check':k,'value':v} for k,v in sorted(counts.items())]).to_csv(OUT/'QUALITY_COUNTS.csv',index=False)
    save('COUNT_RECEIPT.json',{'completed_utc':now(),'counts':dict(counts),'outcome_definition':'2017 distinct nonwithdrawn utility grants per every observed2016 eligible assignee; zeros retained','affiliation_definition':'2016 distinct eligible patent-assignee pairs','field_map':{'affiliation_count_2016':'independent raw source count','degree':'2016 degree','strength':'2016 strength','constraint':'2016 constraint','P':'2016 P','Q':'2016 Q; missing for P<=0','PQ':'2016 PQ'},'outcome_unit_guard':'Sum across assignees counts patent-assignee pairs; it is not the number of distinct patents.'})
    print('COUNTS_COMPLETE',json.dumps(dict(counts)),flush=True)
    # Identity and row-count mismatch blocks model claims, while retaining completed outcome/quality tables.
    if counts['affiliation_count_mismatches']:
        raise ValueError('Independent 2016 affiliation counts differ from metric source; modeling stopped')
    baseline_cols=['affiliation_count_2016','degree','strength']
    base_mask=np.isfinite(data[baseline_cols]).all(axis=1)
    finite=lambda cols:np.isfinite(data[cols]).all(axis=1)
    samples={
      'baseline_complete_cohort':(base_mask,['baseline']),
      'P_PQ_common':(base_mask & finite(['P','PQ']),['baseline','P','PQ']),
      'constraint_common':(base_mask & finite(['constraint','P','PQ']),['baseline','constraint','P','PQ']),
      'P_positive_common':(base_mask & data.P.gt(0) & finite(['constraint','P','Q','PQ']),['baseline','constraint','P','Q','PQ'])}
    sample_manifest=[]; model_rows=[]; coef_rows=[]; transforms=[]; fit_warnings=[]
    sm_available=importlib.util.find_spec('statsmodels') is not None
    if sm_available:
        import statsmodels, statsmodels.api as sm
        receipt['versions']['statsmodels']=statsmodels.__version__
    for sample,(mask,models) in samples.items():
        d=data.loc[mask].copy(); y=d.patent_count_2017.to_numpy(float)
        sample_manifest.append({'sample':sample,'n':len(d),'excluded_from_full_cohort':len(data)-len(d),'assignee_ids_sha256':ids_sha(d.assignee_id),'outcome_sum':int(y.sum()),'outcome_zero_count':int((y==0).sum()),'outcome_mean':float(y.mean()) if len(y) else None,'outcome_variance_population':float(y.var()) if len(y) else None,'models':models})
        pd.DataFrame({'assignee_id':d.assignee_id}).to_csv(OUT/f'SAMPLE_{sample}.csv',index=False)
        baseline_result=None
        for metric in models:
            label='baseline' if metric=='baseline' else 'baseline_plus_'+metric
            rec={'sample':sample,'model':label,'metric_added':None if metric=='baseline' else metric,'n':len(d),'status':'PACKAGE_UNAVAILABLE' if not sm_available else 'PENDING'}
            if not sm_available or not len(d):
                if not len(d): rec['status']='EMPTY_SAMPLE'
                model_rows.append(rec);continue
            raw={f'log1p_{k}':np.log1p(d[k].to_numpy(float)) for k in baseline_cols}
            if metric!='baseline':raw[('log1p_'+metric) if metric in ['P','PQ'] else metric]=(np.log1p(d[metric].to_numpy(float)) if metric in ['P','PQ'] else d[metric].to_numpy(float))
            design={'intercept':np.ones(len(d))}
            for name,values in raw.items():
                mean=float(values.mean());sd=float(values.std(ddof=0))
                transforms.append({'sample':sample,'model':label,'term':name,'mean':mean,'population_sd':sd,'constant_omitted':sd<=1e-14})
                if sd>1e-14:design[name]=(values-mean)/sd
            X=pd.DataFrame(design)
            rank=int(np.linalg.matrix_rank(X.to_numpy()))
            rec.update({'design_columns':len(X.columns),'design_rank':rank,'condition_number':float(np.linalg.cond(X.to_numpy()))})
            if rank<len(X.columns):
                rec['status']='RANK_DEFICIENT';model_rows.append(rec);continue
            try:
                with warnings.catch_warnings(record=True) as captured:
                    warnings.simplefilter('always')
                    fit=sm.GLM(y,X,family=sm.families.Poisson()).fit(maxiter=200,tol=1e-8,cov_type='HC0')
                fit_warnings.extend({'sample':sample,'model':label,'category':w.category.__name__,'message':str(w.message)} for w in captured)
                valid=bool(fit.converged and np.isfinite(fit.params).all() and np.isfinite(fit.bse).all() and np.isfinite(fit.aic) and np.isfinite(fit.deviance))
                rec.update({'status':'CONVERGED' if valid else 'INVALID_OR_NONCONVERGED','converged':bool(fit.converged),'covariance_type':fit.cov_type,'iterations':fit.fit_history.get('iteration'),'log_likelihood':float(fit.llf),'aic':float(fit.aic),'deviance':float(fit.deviance),'pearson_chi2':float(fit.pearson_chi2),'df_resid':float(fit.df_resid),'pearson_chi2_per_df':float(fit.pearson_chi2/fit.df_resid) if fit.df_resid>0 else None,'fitted_mean_min':float(fit.fittedvalues.min()),'fitted_mean_max':float(fit.fittedvalues.max())})
                if metric=='baseline' and valid: baseline_result=rec.copy()
                if valid and baseline_result:
                    rec['delta_aic_vs_same_sample_baseline']=rec['aic']-baseline_result['aic']
                    rec['deviance_reduction_vs_same_sample_baseline']=baseline_result['deviance']-rec['deviance']
                if valid:
                    ci=fit.conf_int()
                    for term in X.columns:
                        coef_rows.append({'sample':sample,'model':label,'term':term,'coefficient':fit.params[term],'robust_HC0_se':fit.bse[term],'z':fit.tvalues[term],'p_value':fit.pvalues[term],'ci95_lower':ci.loc[term,0],'ci95_upper':ci.loc[term,1],'coefficient_scale':'one sample population SD of transformed regressor; intercept at regressor means'})
            except Exception as exc:
                rec.update({'status':'FIT_FAILED','error_type':type(exc).__name__,'error_message':str(exc)})
            model_rows.append(rec)
            print('FIT',sample,label,rec['status'],flush=True)
    pd.DataFrame(model_rows).to_csv(OUT/'MODEL_COMPARISONS.csv',index=False,float_format='%.17g')
    pd.DataFrame(coef_rows).to_csv(OUT/'MODEL_COEFFICIENTS.csv',index=False,float_format='%.17g')
    pd.DataFrame(transforms).to_csv(OUT/'MODEL_TRANSFORMATIONS.csv',index=False,float_format='%.17g')
    save('SAMPLE_MANIFEST.json',clean(sample_manifest))
    save('MODEL_WARNINGS.json',clean(fit_warnings))
    assert sha(OUT/'EXTERNAL_PROTOCOL.md')==freeze['sha256']
    stable={p:(Path(p).stat().st_size==r['bytes'] and Path(p).stat().st_mtime_ns==r['mtime_ns']) for p,r in sources.items()}
    assert all(stable.values()),'Concurrent source modification detected'
    failures=[r for r in model_rows if r['status']!='CONVERGED']
    receipt.update({'status':'COUNTS_COMPLETE_MODELS_COMPLETE' if sm_available and not failures else 'COUNTS_COMPLETE_MODELS_PARTIAL_OR_UNAVAILABLE','completed_utc':now(),'elapsed_seconds':time.perf_counter()-start,'counts':dict(counts),'samples':sample_manifest,'model_count':len(model_rows),'model_converged_count':sum(r['status']=='CONVERGED' for r in model_rows),'model_failures':failures,'source_stats_stable':stable,'protocol_hash_unchanged':True,'output_files':{p.name:{'sha256':sha(p),'bytes':p.stat().st_size} for p in OUT.iterdir() if p.is_file() and p.name not in ['RUN_RECEIPT.json','EXTERNAL_VALIDITY_REPORT.md']}})
    save('RUN_RECEIPT.json',clean(receipt))
    print('FINISHED',receipt['status'],flush=True)

if __name__=='__main__':
    try:main()
    except Exception as e:
        save('FAILURE_RECEIPT.json',{'checked_utc':now(),'error_type':type(e).__name__,'message':str(e),'completed_count_files':[(OUT/n).exists() for n in ['OUTCOMES_2017_BY_2016_ASSIGNEE.csv','QUALITY_COUNTS.csv']]})
        raise
