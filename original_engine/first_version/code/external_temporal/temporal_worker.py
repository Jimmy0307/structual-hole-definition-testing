"""Source-gated annual cohorts, training-only Poisson/NB2, fixed future scoring."""
import gc, hashlib, json, platform, time, warnings
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import scipy
from scipy.special import xlogy
import statsmodels
import statsmodels.api as sm
from statsmodels.discrete.discrete_model import NegativeBinomial

OUT=Path(__file__).resolve().parent
REV=OUT.parent;DECADE=REV/'decade_data';TEMPORAL=REV/'temporal_assignee/windows'
TRAIN=list(range(2016,2022));TEST=[2022,2023,2024]
BASE=['log1p_prior_output','log1p_degree','log1p_strength','calendar_feature_year']
GROUPS={'P_PQ_common':['baseline','P','PQ'],'constraint_common':['baseline','constraint','P','PQ'],'P_positive_common':['baseline','constraint','P','Q','PQ']}
def now():return datetime.now(timezone.utc).isoformat()
def sha(p):
    with Path(p).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def clean(x):
    if isinstance(x,dict):return {str(k):clean(v) for k,v in x.items()}
    if isinstance(x,(list,tuple,np.ndarray)):return [clean(v) for v in x]
    if isinstance(x,(float,np.floating)):return float(x) if np.isfinite(x) else None
    if isinstance(x,np.integer):return int(x)
    if isinstance(x,np.bool_):return bool(x)
    return x
def save(n,obj):
    p=OUT/n;assert p.resolve().parent==OUT
    p.write_text(json.dumps(clean(obj),indent=2,allow_nan=False),encoding='utf-8')
def keyhash(df):
    h=hashlib.sha256()
    for year,entity in df[['feature_year','entity_id']].itertuples(index=False,name=None):h.update(f'{int(year)}\t{entity}\n'.encode())
    return h.hexdigest()
SOURCES={}
def source(p,expected=None):
    p=Path(p);before=p.stat();h=sha(p);after=p.stat()
    assert before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns
    if expected:assert h==expected,(str(p),'source hash mismatch')
    SOURCES[str(p)]={'sha256':h,'bytes':before.st_size,'mtime_ns':before.st_mtime_ns}
    return h

def readiness():
    final=json.loads((DECADE/'FINAL_RECEIPT.json').read_text())
    assert final['status']=='PASS_PREPARATORY_DECADE_INPUT_INTEGRITY_ONLY'
    assert final['years']==list(range(2016,2026))
    source(DECADE/'FINAL_RECEIPT.json');source(DECADE/'ASSIGNEE_SCAN_RECEIPT.json')
    mapped=[]
    for y in range(2016,2025):
        folder=TEMPORAL/f'year_{y}';receipt=folder/'EXECUTION_RECEIPT.json';p=folder/'NODE_LEVEL_CORE.parquet'
        assert receipt.is_file() and p.is_file(),f'WAIT_NEEDED_FINAL_YEAR_{y}'
        j=json.loads(receipt.read_text())
        assert j['status']=='COMPLETE_ACCEPTED_CORE_ONLY' and j['years']==[y] and j['window_kind']=='yearly'
        assert j['validation']['status']=='PASS_SAVED_CORE_IDENTITIES_AND_DOMAINS'
        source(receipt);source(p,j['node_parquet_sha256'])
        mapped.append({'feature_year':y,'final_parquet':str(p),'receipt':str(receipt),'node_parquet_sha256':j['node_parquet_sha256'],'status':j['status']})
    gate={'checked_utc':now(),'status':'READY_ALL_NINE_FINAL_ANNUAL_FEATURES_AND_TEN_YEAR_INPUTS','actual_schema_mapping':{'NODE_LEVEL_METRIC_COMPARISON_logical_output':'NODE_LEVEL_CORE.parquet','assignee_id':'node_id','prior_output_metric':'membership_count'},'annual_sources':mapped,'needed_features':TRAIN+TEST,'2025_feature_not_read':True,'pooled_and_rolling_windows_not_read':True,'source_release':'UNVERIFIED','disambiguation':'CURRENT_RETROSPECTIVE_NOT_AS_OF_YEAR','readiness_wait_needed':False}
    save('SOURCE_READINESS_RECEIPT.json',gate)
    return gate

def count_annual():
    annual={};quality=[]
    for y in range(2016,2026):
        rp=DECADE/f'year_receipts/ASSIGNEE/{y}.json';j=json.loads(rp.read_text());source(rp)
        assert j['status']=='PASS_YEAR_INPUT_INTEGRITY' and j['year']==y and j['layer']=='ASSIGNEE'
        up=DECADE/f'universe/year={y}/grants.parquet';source(up)
        u=pq.ParquetFile(up).read(columns=['patent_id','grant_year','patent_date','primary']).to_pandas()
        assert u.primary.all() and u.grant_year.eq(y).all() and u.patent_id.is_unique
        assert pd.to_datetime(u.patent_date).dt.year.eq(y).all()
        allowed=set(u.patent_id);assert len(allowed)==j['canonical_primary_patents']
        seen=set();entities=Counter();patents=set();blank=0;dup=0;rawrows=0
        files=[f for f in j['files'] if f['path'].startswith('incidence/ASSIGNEE/')]
        assert len(files)==8
        for f in files:
            p=DECADE/f['path'];source(p,f['sha256'])
            pf=pq.ParquetFile(p);assert pf.metadata.num_rows==f['rows']
            for batch in pf.iter_batches(batch_size=100000,columns=['patent_id','entity_id','grant_year']):
                d=batch.to_pandas();assert d.grant_year.eq(y).all();rawrows+=len(d)
                for pid,eid in d[['patent_id','entity_id']].itertuples(index=False,name=None):
                    assert pid in allowed
                    if not pid.strip() or not eid.strip():blank+=1;continue
                    pair=(pid,eid)
                    if pair in seen:dup+=1;continue
                    seen.add(pair);entities[eid]+=1;patents.add(pid)
        assert len(seen)==j['unique_incidence_rows'] and len(entities)==j['unique_entity_ids']
        assert len(patents)==j['unique_patent_ids_with_incidence'] and blank==0
        annual[y]=pd.Series(dict(entities),name='distinct_patent_count',dtype='int64').sort_index()
        annual[y].rename_axis('entity_id').reset_index().to_parquet(OUT/f'ANNUAL_OUTPUT_COUNTS_{y}.parquet',index=False)
        quality.append({'year':y,'primary_nonwithdrawn_utility_grants':len(allowed),'incidence_rows_read':rawrows,'independently_distinct_patent_entity_pairs':len(seen),'duplicate_partition_pairs':dup,'upstream_raw_duplicate_pairs':j['duplicate_patent_entity_rows'],'blank_id_rows':blank,'positive_output_assignees':len(entities),'grants_with_assignee':len(patents),'grants_without_assignee':len(allowed)-len(patents)})
        print('ANNUAL_COUNTS_DONE',y,len(entities),len(seen),flush=True)
        del u,allowed,seen,entities,patents;gc.collect()
    pd.DataFrame(quality).to_csv(OUT/'ANNUAL_INPUT_QUALITY.csv',index=False)
    return annual

def cohorts(annual):
    frames=[];receipts=[]
    fields=['node_id','window','window_kind','start_year','end_year','observed','membership_count','degree','strength','constraint','P','Q','PQ']
    for y in range(2016,2025):
        p=TEMPORAL/f'year_{y}/NODE_LEVEL_CORE.parquet';d=pd.read_parquet(p,columns=fields)
        assert d.node_id.is_unique and d.observed.all() and d.start_year.eq(y).all() and d.end_year.eq(y).all()
        assert d.window.eq(f'year_{y}').all() and d.window_kind.eq('yearly').all()
        d=d.rename(columns={'node_id':'entity_id'})
        assert set(d.entity_id)==set(annual[y].index)
        d['prior_output']=d.entity_id.map(annual[y]);assert d.prior_output.eq(d.membership_count).all()
        d['next_year_output']=d.entity_id.map(annual[y+1]).fillna(0).astype('int64')
        d['feature_year']=y;d['outcome_year']=y+1;d['split']='train' if y in TRAIN else 'heldout'
        assert d.prior_output.gt(0).all() and d.loc[d.P.le(0),'Q'].isna().all()
        assert d.loc[d.degree.eq(0),'constraint'].isna().all()
        d=d[['entity_id','feature_year','outcome_year','split','prior_output','degree','strength','constraint','P','Q','PQ','next_year_output']].sort_values('entity_id').reset_index(drop=True)
        d.to_parquet(OUT/f'COHORT_{y}_TO_{y+1}.parquet',index=False)
        receipts.append({'feature_year':y,'outcome_year':y+1,'split':d.split.iloc[0],'n':len(d),'unique_assignees':d.entity_id.nunique(),'zero_target_n':int(d.next_year_output.eq(0).sum()),'target_sum_patent_entity_assignments':int(d.next_year_output.sum()),'prior_membership_mismatches':0,'missing_feature_rows':0,'pair_keys_sha256':keyhash(d),'target_max':int(d.next_year_output.max()),'target_mean':float(d.next_year_output.mean()),'observation_status':'FULL_ONE_YEAR_CALENDAR_WITHIN_LOCAL_SNAPSHOT','current_snapshot_entity_resolution_leakage':True})
        frames.append(d)
    save('COHORT_RECEIPTS.json',receipts)
    allrows=pd.concat(frames,ignore_index=True);assert not allrows.duplicated(['feature_year','entity_id']).any()
    return allrows,receipts

def groupmask(d,group):
    cols=['prior_output','degree','strength','P','PQ']
    if group!='P_PQ_common':cols+=['constraint']
    if group=='P_positive_common':cols+=['Q']
    mask=np.isfinite(d[cols]).all(axis=1)
    if group=='P_positive_common':mask&=d.P.gt(0)
    return mask
def raw_design(d,metric):
    raw={'log1p_prior_output':np.log1p(d.prior_output.to_numpy(float)),'log1p_degree':np.log1p(d.degree.to_numpy(float)),'log1p_strength':np.log1p(d.strength.to_numpy(float)),'calendar_feature_year':d.feature_year.to_numpy(float)-2016.}
    if metric!='baseline':raw['log1p_'+metric if metric in ['P','PQ'] else metric]=np.log1p(d[metric].to_numpy(float)) if metric in ['P','PQ'] else d[metric].to_numpy(float)
    return raw
def build_design(d,metric,scales=None):
    raw=raw_design(d,metric);X={'intercept':np.ones(len(d))};learned=[]
    for term,values in raw.items():
        if scales is None:
            mean=float(values.mean());sd=float(values.std(ddof=0));omit=sd<=1e-14
        else:
            v=next(x for x in scales if x['term']==term);mean=v['mean_train'];sd=v['population_sd_train'];omit=v['constant_omitted']
        learned.append({'term':term,'mean_train':mean,'population_sd_train':sd,'constant_omitted':omit,'fit_scope':'training_2016_2021_only'})
        if not omit:X[term]=(values-mean)/sd
    return np.column_stack(list(X.values())),list(X),learned

def fit_one(y,X,ids,family,initial,terms):
    clusters,names=pd.factorize(ids,sort=True)
    rank=int(np.linalg.matrix_rank(X));rec={'family':family,'n_train':len(y),'clusters_train':len(names),'design_rank':rank,'mean_design_columns':X.shape[1],'condition_number':float(np.linalg.cond(X)),'covariance_type':'assignee_cluster','cluster_use_correction':True,'cluster_df_correction':True,'alpha_fit_scope':'training_only' if family=='NB2' else 'not_applicable'}
    if rank<X.shape[1]:return {**rec,'status':'RANK_DEFICIENT'},[],None,None,[]
    caught=[]
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            kw={'groups':clusters,'use_correction':True,'df_correction':True}
            if family=='Poisson':
                fit=sm.GLM(y,X,family=sm.families.Poisson()).fit(maxiter=200,tol=1e-8,cov_type='cluster',cov_kwds=kw)
                converged=bool(fit.converged);alpha=None
                diag={'iterations':fit.fit_history.get('iteration')}
            else:
                if initial is None:raise ValueError('Same-design Poisson training initializer unavailable')
                mod=NegativeBinomial(y,X,loglike_method='nb2')
                fit=mod.fit(start_params=np.r_[initial,1.],method='bfgs',maxiter=2000,gtol=1e-6,disp=False,cov_type='cluster',cov_kwds=kw)
                converged=bool(fit.mle_retvals.get('converged',False));alpha=float(fit.params[-1])
                diag={'optimizer_warnflag':fit.mle_retvals.get('warnflag'),'optimizer_function_calls':fit.mle_retvals.get('fcalls'),'optimizer_gopt_max_abs':float(np.max(np.abs(fit.mle_retvals.get('gopt',[np.nan])))),'score_per_row_max_abs':float(np.max(np.abs(mod.score(fit.params)))/len(y))}
        params=np.asarray(fit.params);bse=np.asarray(fit.bse);cov=np.asarray(fit.cov_params());beta=params[:X.shape[1]]
        mu=np.exp(X@beta);finite=bool(np.isfinite(params).all() and np.isfinite(bse).all() and np.isfinite(cov).all() and np.isfinite(mu).all() and (mu>0).all() and np.isfinite(fit.aic))
        eig=np.linalg.eigvalsh((cov+cov.T)/2) if np.isfinite(cov).all() else np.array([np.nan])
        psd=bool(np.isfinite(eig).all() and eig.min()>=-1e-8*max(1.,abs(eig).max()))
        valid=bool(converged and finite and psd and (alpha is None or np.isfinite(alpha) and alpha>0))
        variance=mu if alpha is None else mu+alpha*mu**2;pearson=float(np.sum((y-mu)**2/variance));df=len(y)-rank
        rec.update({'status':'USABLE_CONVERGED' if valid else 'INVALID_OR_NONCONVERGED','converged':converged,'alpha_train':alpha,'log_likelihood_train':float(fit.llf),'aic_train':float(fit.aic),'likelihood_parameters':len(params),'pearson_chi2_train':pearson,'pearson_df_n_minus_mean_rank':df,'pearson_chi2_per_df_train':pearson/df,'covariance_finite':bool(np.isfinite(cov).all()),'covariance_psd':psd,'covariance_min_eigenvalue':float(eig.min()),'train_outcome_sum':int(y.sum()),'train_outcome_max':int(y.max()),'train_mu_max':float(mu.max()),'captured_warnings':len(caught),**diag})
        coefficients=[]
        if valid:
            ci=np.asarray(fit.conf_int());allterms=terms+(['alpha'] if family=='NB2' else [])
            for i,term in enumerate(allterms):coefficients.append({'term':term,'coefficient':float(params[i]),'assignee_cluster_se':float(bse[i]),'nominal_p_value':float(np.asarray(fit.pvalues)[i]),'ci95_lower':float(ci[i,0]),'ci95_upper':float(ci[i,1])})
        return rec,coefficients,beta if valid else None,alpha,[{'category':w.category.__name__,'message':str(w.message)} for w in caught]
    except Exception as e:
        return {**rec,'status':'FIT_FAILED','error_type':type(e).__name__,'error_message':str(e)},[],None,None,[{'category':w.category.__name__,'message':str(w.message)} for w in caught]

def train_evaluate(data):
    modelrows=[];coefrows=[];scalerows=[];samples=[];evalrows=[];warningrows=[];parameters=[]
    train_all=set(data.loc[data.feature_year.isin(TRAIN),'entity_id'])
    for group,models in GROUPS.items():
        common=data.loc[groupmask(data,group)].copy()
        train=common.loc[common.feature_year.isin(TRAIN)].copy()
        y=train.next_year_output.to_numpy(float);train_entities=set(train.entity_id)
        for years,split in [(TRAIN,'train')]+[([yr],'heldout') for yr in TEST]:
            part=common.loc[common.feature_year.isin(years)]
            ids=set(part.entity_id)
            roster=part[['feature_year','entity_id']].copy();roster.to_parquet(OUT/f'SAMPLE_{group}_{split}_{min(years)}_{max(years)}.parquet',index=False)
            samples.append({'sample_group':group,'split':split,'feature_years':years,'target_years':[yr+1 for yr in years],'n':len(part),'distinct_assignees':len(ids),'repeated_entity_rows':len(part)-len(ids),'entity_overlap_with_same_group_train':len(ids&train_entities),'new_entities_vs_same_group_train':len(ids-train_entities),'entity_overlap_with_all_train_cohorts':len(ids&train_all),'pair_keys_sha256':keyhash(part),'outcome_sum':int(part.next_year_output.sum()),'outcome_zero_n':int(part.next_year_output.eq(0).sum()),'entity_disjoint_holdout':False,'disambiguation_leakage_flag':True})
        for metric in models:
            label='baseline' if metric=='baseline' else 'baseline_plus_'+metric
            X,terms,scales=build_design(train,metric)
            scalerows.extend({'sample_group':group,'model':label,**x} for x in scales)
            initial=None
            for family in ['Poisson','NB2']:
                rec,co,beta,alpha,ws=fit_one(y,X,train.entity_id.to_numpy(),family,initial,terms)
                rec={'sample_group':group,'model':label,'metric_added':None if metric=='baseline' else metric,'train_pair_keys_sha256':keyhash(train),**rec}
                if family=='Poisson':initial=beta
                modelrows.append(rec)
                coefrows.extend({'sample_group':group,'model':label,'family':family,**c} for c in co)
                warningrows.extend({'sample_group':group,'model':label,'family':family,**w} for w in ws)
                print('TRAIN_FIT',group,label,family,rec['status'],'max_y',rec.get('train_outcome_max'),'alpha',rec.get('alpha_train'),flush=True)
                if beta is not None:
                    parameters.append({'sample_group':group,'model':label,'family':family,'terms':terms,'beta_train':beta.tolist(),'alpha_train':alpha,'alpha_scope':'training_only_fixed_for_all_heldouts','training_feature_years':TRAIN,'scales_train':scales})
                    for year in TEST:
                        test=common.loc[common.feature_year.eq(year)]
                        Xt,nt,_=build_design(test,metric,scales);assert nt==terms
                        actual=test.next_year_output.to_numpy(float)
                        with np.errstate(over='ignore',invalid='ignore'):mu=np.exp(Xt@beta)
                        valid=bool(np.isfinite(mu).all() and (mu>0).all())
                        er={'sample_group':group,'model':label,'family':family,'feature_year':year,'outcome_year':year+1,'n':len(test),'pair_keys_sha256':keyhash(test),'alpha_train_fixed':alpha,'coefficient_refit_on_heldout':False,'alpha_refit_on_heldout':False,'transformation_fit_on_heldout':False,'prediction_nonfinite_n':int((~np.isfinite(mu)).sum()),'prediction_nonpositive_n':int((mu<=0).sum()),'status':'SCORED_FIXED_TRAIN_MODEL' if valid else 'INVALID_PREDICTION_MEAN'}
                        if valid:
                            loss=2*(xlogy(actual,actual/mu)-(actual-mu));absolute=np.abs(actual-mu)
                            er.update({'poisson_deviance_mean':float(loss.mean()),'poisson_deviance_sum':float(loss.sum()),'mae':float(absolute.mean()),'absolute_error_sum':float(absolute.sum()),'actual_sum':int(actual.sum()),'actual_zero_n':int((actual==0).sum()),'actual_mean':float(actual.mean()),'actual_max':float(actual.max()),'predicted_sum':float(mu.sum()),'predicted_mean':float(mu.mean()),'predicted_max':float(mu.max())})
                            pred=test[['entity_id','feature_year','outcome_year','next_year_output']].copy();pred['predicted_mean']=mu;pred['alpha_train_fixed']=np.nan if alpha is None else alpha
                            pred.to_parquet(OUT/f'PREDICTIONS_{group}_{label}_{family}_{year}.parquet',index=False)
                        evalrows.append(er)
                pd.DataFrame(modelrows).to_csv(OUT/'TRAINING_MODELS.csv',index=False,float_format='%.17g')
                pd.DataFrame(coefrows).to_csv(OUT/'TRAINING_COEFFICIENTS.csv',index=False,float_format='%.17g')
                save('TRAINING_WARNINGS.json',warningrows);save('TRAINING_PARAMETERS.json',parameters)
                del co,beta;gc.collect()
            del X;gc.collect()
        del common,train;gc.collect()
    evaluation=pd.DataFrame(evalrows)
    for (group,family,year),indices in evaluation.groupby(['sample_group','family','feature_year']).groups.items():
        block=evaluation.loc[indices];baseline=block.loc[block.model.eq('baseline')&block.status.eq('SCORED_FIXED_TRAIN_MODEL')]
        if len(baseline):
            b=baseline.iloc[0]
            assert block.n.eq(b.n).all() and block.pair_keys_sha256.eq(b.pair_keys_sha256).all()
            evaluation.loc[indices,'delta_poisson_deviance_vs_same_group_baseline']=block.poisson_deviance_mean-b.poisson_deviance_mean
            evaluation.loc[indices,'delta_mae_vs_same_group_baseline']=block.mae-b.mae
    evaluation.to_csv(OUT/'HELDOUT_EVALUATION.csv',index=False,float_format='%.17g')
    agg=[]
    for (group,model,family),b in evaluation.loc[evaluation.status.eq('SCORED_FIXED_TRAIN_MODEL')].groupby(['sample_group','model','family']):
        agg.append({'sample_group':group,'model':model,'family':family,'heldout_cohorts':len(b),'n_heldout':int(b.n.sum()),'poisson_deviance_mean':float(b.poisson_deviance_sum.sum()/b.n.sum()),'mae':float(b.absolute_error_sum.sum()/b.n.sum())})
    a=pd.DataFrame(agg)
    for (group,family),ix in a.groupby(['sample_group','family']).groups.items():
        block=a.loc[ix];base=block.loc[block.model.eq('baseline')]
        if len(base):
            a.loc[ix,'delta_poisson_deviance_vs_same_group_baseline']=block.poisson_deviance_mean-base.iloc[0].poisson_deviance_mean
            a.loc[ix,'delta_mae_vs_same_group_baseline']=block.mae-base.iloc[0].mae
    a.to_csv(OUT/'HELDOUT_AGGREGATE.csv',index=False,float_format='%.17g')
    pd.DataFrame(scalerows).to_csv(OUT/'TRAINING_TRANSFORMATIONS.csv',index=False,float_format='%.17g')
    save('SPLIT_SAMPLE_RECEIPTS.json',samples)
    return modelrows,evalrows,samples

def main():
    started=time.perf_counter();freeze=json.loads((OUT/'PROTOCOL_FREEZE_RECEIPT.json').read_text())
    assert sha(OUT/'EXTERNAL_TEMPORAL_PROTOCOL.md')==freeze['protocol_sha256']
    save('RUN_RECEIPT.json',{'status':'STARTED','started_utc':now(),'protocol':freeze,'script_sha256':sha(__file__)})
    gate=readiness();annual=count_annual();data,counts=cohorts(annual);del annual;gc.collect()
    save('SOURCE_MANIFEST.json',SOURCES)
    models,evaluations,samples=train_evaluate(data)
    stable={p:sha(p)==x['sha256'] for p,x in SOURCES.items()};assert all(stable.values())
    assert sha(OUT/'EXTERNAL_TEMPORAL_PROTOCOL.md')==freeze['protocol_sha256']
    ok=sum(x['status']=='USABLE_CONVERGED' for x in models);scored=sum(x['status']=='SCORED_FIXED_TRAIN_MODEL' for x in evaluations)
    status='COMPLETE_FIXED_OUT_OF_TIME_PATENT_OUTPUT_COMPONENT' if ok==24 and scored==72 else 'PARTIAL_MODEL_OR_EVALUATION_FAILURE_NOT_PASS'
    save('RUN_RECEIPT.json',{'status':status,'completed_utc':now(),'elapsed_seconds':time.perf_counter()-started,'protocol':freeze,'script_sha256':sha(__file__),'train_feature_years':TRAIN,'train_target_years':[y+1 for y in TRAIN],'heldout_feature_years':TEST,'heldout_target_years':[y+1 for y in TEST],'excluded_2025_feature_target_2026':'UNOBSERVED_CENSORED_EXCLUDED','2024_to_2025':'FULL_ONE_YEAR_CALENDAR_INTERVAL_WITHIN_LOCAL_SNAPSHOT','annual_cohort_rows':len(data),'training_fits_requested':24,'usable_training_fits':ok,'heldout_evaluations_requested':72,'heldout_evaluations_scored':scored,'same_entity_cluster_covariance':True,'heldout_tuning':False,'NB2_alpha_train_only':True,'posthoc_family_selection_relative_initial_study':True,'official_provenance':'UNVERIFIED','current_snapshot_disambiguation_temporal_leakage':True,'whole_phaseK_or_complete_external_validity':False,'versions':{'python':platform.python_version(),'pandas':pd.__version__,'numpy':np.__version__,'pyarrow':pa.__version__,'scipy':scipy.__version__,'statsmodels':statsmodels.__version__},'source_hashes_unchanged':stable,'output_files':{p.name:{'sha256':sha(p),'bytes':p.stat().st_size} for p in OUT.iterdir() if p.is_file() and p.name not in ['RUN_RECEIPT.json','EXECUTION_LOG.txt','RESOURCE_RECEIPT.json','EXTERNAL_TEMPORAL_REPORT.md','VALIDATION_RECEIPT.json']}})
    print('TEMPORAL_FINISHED',status,ok,scored,flush=True)
if __name__=='__main__':
    try:main()
    except Exception as e:
        save('FAILURE_RECEIPT.json',{'checked_utc':now(),'status':'FAILED_OR_INCOMPLETE_NOT_PASS','error_type':type(e).__name__,'message':str(e)})
        raise
