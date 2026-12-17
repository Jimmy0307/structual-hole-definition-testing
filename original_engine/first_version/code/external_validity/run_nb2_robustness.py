"""Fixed post-hoc NB2 robustness on the preserved Poisson samples/designs."""
import hashlib, importlib.util, json, platform, time, warnings
from datetime import datetime, timezone
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import xlogy

OUT=Path(__file__).resolve().parent
def sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def clean(x):
    if isinstance(x,dict):return {str(k):clean(v) for k,v in x.items()}
    if isinstance(x,(np.ndarray,list,tuple)):return [clean(v) for v in x]
    if isinstance(x,(float,np.floating)):return float(x) if np.isfinite(x) else None
    if isinstance(x,np.integer):return int(x)
    if isinstance(x,np.bool_):return bool(x)
    return x
def save(name,obj):
    p=OUT/name
    assert p.resolve().parent==OUT
    p.write_text(json.dumps(clean(obj),indent=2,allow_nan=False),encoding='utf-8')
def idsha(values):return hashlib.sha256(('\n'.join(values)+'\n').encode()).hexdigest()

def main():
    t0=time.perf_counter()
    freeze=json.loads((OUT/'NB2_PROTOCOL_FREEZE_RECEIPT.json').read_text())
    assert sha(OUT/'NB2_PROTOCOL_AMENDMENT.md')==freeze['amendment_sha256']
    erratum=json.loads((OUT/'NB2_ERRATUM_FREEZE_RECEIPT.json').read_text())
    assert sha(OUT/'NB2_IMPLEMENTATION_ERRATUM.md')==erratum['erratum_sha256']
    original={p.name:sha(p) for p in OUT.iterdir() if p.is_file() and not p.name.startswith(('NB2_','run_nb2_','write_nb2_'))}
    receipt={'status':'STARTED','started_utc':now(),'amendment':freeze,'implementation_erratum':erratum,'attempt':'corrected fixed initialization; failed first attempt preserved','script_sha256':sha(__file__),'preserved_poisson_artifact_hashes_before':original,'estimator':'statsmodels.discrete.discrete_model.NegativeBinomial(loglike_method=nb2)','optimizer':{'method':'bfgs','maxiter':2000,'gtol':1e-6,'disp':False,'retry':False},'covariance':'HC0','alpha':'Independently estimated by maximum likelihood for each fit','pearson_df_convention':'n - mean_design_rank; alpha not subtracted','posthoc':True,'versions':{'python':platform.python_version(),'pandas':pd.__version__,'numpy':np.__version__}}
    save('NB2_RUN_RECEIPT.json',receipt)
    if importlib.util.find_spec('statsmodels') is None:
        receipt.update({'status':'PACKAGE_UNAVAILABLE','reason':'statsmodels not installed; no installation attempted','completed_utc':now()});save('NB2_RUN_RECEIPT.json',receipt);return
    import statsmodels
    from statsmodels.discrete.discrete_model import NegativeBinomial
    receipt['versions']['statsmodels']=statsmodels.__version__
    outcomes=pd.read_csv(OUT/'OUTCOMES_2017_BY_2016_ASSIGNEE.csv',dtype={'assignee_id':str},float_precision='round_trip').set_index('assignee_id')
    poisson=pd.read_csv(OUT/'MODEL_COMPARISONS.csv',float_precision='round_trip')
    poisson_coeff=pd.read_csv(OUT/'MODEL_COEFFICIENTS.csv',float_precision='round_trip')
    scales=pd.read_csv(OUT/'MODEL_TRANSFORMATIONS.csv',float_precision='round_trip')
    samples=json.loads((OUT/'SAMPLE_MANIFEST.json').read_text())
    assert outcomes.index.is_unique and len(poisson)==13
    rows=[];coeff=[];issues=[]
    for sample in samples:
        name=sample['sample']
        ids=pd.read_csv(OUT/f'SAMPLE_{name}.csv',dtype=str).assignee_id
        assert idsha(ids)==sample['assignee_ids_sha256']
        d=outcomes.loc[ids]
        assert len(d)==sample['n'] and d.patent_count_2017.sum()==sample['outcome_sum']
        if name=='P_positive_common':assert d.P.gt(0).all() and d.Q.notna().all()
        y=d.patent_count_2017.to_numpy(float)
        for metric in sample['models']:
            label='baseline' if metric=='baseline' else 'baseline_plus_'+metric
            original_fit=poisson.loc[poisson['sample'].eq(name) & poisson.model.eq(label)].iloc[0]
            design={'intercept':np.ones(len(d))}
            transformation=scales.loc[scales['sample'].eq(name) & scales.model.eq(label)]
            for term in transformation.to_dict('records'):
                column=term['term']
                values=np.log1p(d[column[len('log1p_'):]].to_numpy(float)) if column.startswith('log1p_') else d[column].to_numpy(float)
                assert np.isclose(values.mean(),term['mean'],rtol=1e-12,atol=1e-12)
                assert np.isclose(values.std(ddof=0),term['population_sd'],rtol=1e-12,atol=1e-12)
                if not term['constant_omitted']:design[column]=(values-term['mean'])/term['population_sd']
            X=pd.DataFrame(design)
            rank=int(np.linalg.matrix_rank(X.to_numpy()))
            assert len(X.columns)==int(original_fit.design_columns)
            model_row={'sample':name,'model':label,'metric_added':None if metric=='baseline' else metric,'n':len(d),'sample_ids_sha256':sample['assignee_ids_sha256'],'mean_design_columns':len(X.columns),'mean_design_rank':rank,'likelihood_parameter_count':len(X.columns)+1,'design_condition_number':float(np.linalg.cond(X.to_numpy())),'poisson_aic':float(original_fit.aic),'poisson_deviance':float(original_fit.deviance),'poisson_pearson_chi2_per_df':float(original_fit.pearson_chi2_per_df),'status':'PENDING','optimizer':'bfgs','initialization':'same-design Poisson GLM beta, alpha=1; numpy mean design','covariance_type':'HC0'}
            if rank<len(X.columns):
                model_row['status']='RANK_DEFICIENT';rows.append(model_row);continue
            caught=[]
            try:
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter('always')
                    initial=poisson_coeff.loc[poisson_coeff['sample'].eq(name)&poisson_coeff.model.eq(label)].set_index('term').loc[X.columns,'coefficient'].to_numpy(float)
                    model=NegativeBinomial(y,X.to_numpy(),loglike_method='nb2')
                    fit=model.fit(start_params=np.r_[initial,1.0],method='bfgs',maxiter=2000,gtol=1e-6,disp=False,cov_type='HC0')
                names=list(X.columns)+['alpha']
                params=pd.Series(np.asarray(fit.params),index=names)
                bse=pd.Series(np.asarray(fit.bse),index=names)
                beta=params.loc[X.columns].to_numpy(float)
                alpha=float(params['alpha'])
                mu=np.exp(X.to_numpy()@beta)
                cov=np.asarray(fit.cov_params(),dtype=float)
                finite_cov=bool(np.isfinite(cov).all())
                eig=np.linalg.eigvalsh((cov+cov.T)/2) if finite_cov else np.array([np.nan])
                psd=bool(finite_cov and eig.min()>=-1e-8*max(1.,abs(eig).max()))
                converged=bool(fit.mle_retvals.get('converged',False))
                finite=bool(np.isfinite(params).all() and np.isfinite(bse).all() and np.isfinite(fit.llf) and np.isfinite(fit.aic) and np.isfinite(mu).all() and (mu>0).all())
                valid=bool(converged and finite and alpha>0 and psd)
                invalid=[]
                if not converged:invalid.append('optimizer did not converge')
                if not finite:invalid.append('nonfinite parameter/SE/likelihood/fitted mean')
                if alpha<=0:invalid.append('alpha not positive')
                if not psd:invalid.append('covariance nonfinite or not PSD within tolerance')
                model_row.update({'status':'USABLE_CONVERGED' if valid else 'UNUSABLE_DIAGNOSTICS','failure_reason':'; '.join(invalid),'converged':converged,'alpha':alpha,'alpha_HC0_se':float(bse['alpha']),'log_likelihood':float(fit.llf),'aic':float(fit.aic),'delta_aic_NB2_minus_same_design_Poisson':float(fit.aic-original_fit.aic),'covariance_finite':finite_cov,'covariance_psd':psd,'covariance_min_eigenvalue':float(eig.min()),'optimizer_warnflag':fit.mle_retvals.get('warnflag'),'optimizer_function_calls':fit.mle_retvals.get('fcalls'),'optimizer_gradient_calls':fit.mle_retvals.get('gcalls'),'iterations_if_exposed':fit.mle_retvals.get('iterations'),'optimizer_gopt_max_abs':float(np.max(np.abs(fit.mle_retvals.get('gopt',[np.nan])))),'score_per_observation_max_abs':float(np.max(np.abs(model.score(fit.params)))/len(d)),'fitted_mu_min':float(mu.min()),'fitted_mu_max':float(mu.max()),'captured_warning_count':len(caught)})
                if finite and alpha>0:
                    pearson=float(np.sum((y-mu)**2/(mu+alpha*mu**2)))
                    dev=float(2*np.sum(xlogy(y,y/mu)-(y+1/alpha)*(np.log1p(alpha*y)-np.log1p(alpha*mu))))
                    df=len(d)-rank
                    model_row.update({'nb2_pearson_chi2':pearson,'pearson_df_n_minus_mean_rank':df,'nb2_pearson_chi2_per_df':pearson/df if df>0 else None,'nb2_deviance_at_fitted_alpha':dev,'fitted_variance_min':float((mu+alpha*mu**2).min()),'fitted_variance_max':float((mu+alpha*mu**2).max())})
                if valid:
                    assert np.isclose(fit.aic,-2*fit.llf+2*(len(X.columns)+1))
                    ci=np.asarray(fit.conf_int())
                    for idx,term in enumerate(names):
                        coeff.append({'sample':name,'model':label,'term':term,'coefficient':float(params[term]),'HC0_se':float(bse[term]),'z':float(np.asarray(fit.tvalues)[idx]),'p_value':float(np.asarray(fit.pvalues)[idx]),'ci95_lower':float(ci[idx,0]),'ci95_upper':float(ci[idx,1]),'parameter_scale':'NB2 alpha' if term=='alpha' else 'one sample population SD of original frozen transformed regressor; intercept at predictor means'})
            except Exception as e:
                model_row.update({'status':'FIT_FAILED','error_type':type(e).__name__,'failure_reason':str(e)})
            finally:
                issues.extend({'sample':name,'model':label,'category':w.category.__name__,'message':str(w.message)} for w in caught)
            rows.append(model_row)
            print('NB2_FIT',name,label,model_row['status'],'alpha',model_row.get('alpha'),'dispersion',model_row.get('nb2_pearson_chi2_per_df'),flush=True)
            pd.DataFrame(rows).to_csv(OUT/'NB2_MODEL_COMPARISONS.csv',index=False,float_format='%.17g')
            save('NB2_MODEL_WARNINGS.json',issues)
    result=pd.DataFrame(rows)
    result['delta_aic_vs_same_sample_NB2_baseline']=np.nan
    for name in result['sample'].unique():
        b=result.loc[result['sample'].eq(name)&result.model.eq('baseline')&result.status.eq('USABLE_CONVERGED')]
        if len(b):
            mask=result['sample'].eq(name)&result.status.eq('USABLE_CONVERGED')
            result.loc[mask,'delta_aic_vs_same_sample_NB2_baseline']=result.loc[mask,'aic']-b.iloc[0].aic
    result.to_csv(OUT/'NB2_MODEL_COMPARISONS.csv',index=False,float_format='%.17g')
    coef=pd.DataFrame(coeff)
    coef.to_csv(OUT/'NB2_MODEL_COEFFICIENTS.csv',index=False,float_format='%.17g')
    sensitivity=[]
    for rec in rows:
        if rec['metric_added'] is None:continue
        metric=rec['metric_added'];term='log1p_'+metric if metric in ['P','PQ'] else metric
        p=poisson_coeff.loc[poisson_coeff['sample'].eq(rec['sample'])&poisson_coeff.model.eq(rec['model'])&poisson_coeff.term.eq(term)]
        n=coef.loc[coef['sample'].eq(rec['sample'])&coef.model.eq(rec['model'])&coef.term.eq(term)] if len(coef) else pd.DataFrame()
        row={'sample':rec['sample'],'model':rec['model'],'term':term,'nb2_fit_status':rec['status']}
        if len(p):
            a=p.iloc[0];row.update({'poisson_coefficient':float(a.coefficient),'poisson_ci95_lower':float(a.ci95_lower),'poisson_ci95_upper':float(a.ci95_upper),'poisson_p_value':float(a.p_value),'poisson_HC0_interval_excludes_zero':bool(a.ci95_lower>0 or a.ci95_upper<0)})
        if len(n):
            b=n.iloc[0];row.update({'nb2_coefficient':float(b.coefficient),'nb2_ci95_lower':float(b.ci95_lower),'nb2_ci95_upper':float(b.ci95_upper),'nb2_p_value':float(b.p_value),'nb2_HC0_interval_excludes_zero':bool(b.ci95_lower>0 or b.ci95_upper<0),'same_coefficient_direction':bool(np.sign(a.coefficient)==np.sign(b.coefficient)) if len(p) else None})
        sensitivity.append(row)
    pd.DataFrame(sensitivity).to_csv(OUT/'NB2_FAMILY_SENSITIVITY.csv',index=False,float_format='%.17g')
    unchanged={name:sha(OUT/name)==digest for name,digest in original.items()}
    assert all(unchanged.values()),'Preserved Poisson artifacts changed during NB2 task'
    assert sha(OUT/'NB2_PROTOCOL_AMENDMENT.md')==freeze['amendment_sha256']
    usable=int(result.status.eq('USABLE_CONVERGED').sum())
    receipt.update({'status':'COMPLETE_13_USABLE_NB2_FITS' if usable==13 and len(result)==13 else 'PARTIAL_OR_FAILED_NB2_FITS','completed_utc':now(),'elapsed_seconds':time.perf_counter()-t0,'fits_requested':13,'fits_attempted':len(result),'usable_converged_fits':usable,'captured_warnings':len(issues),'fit_statuses':result.status.value_counts().to_dict(),'poisson_artifacts_unchanged':unchanged,'amendment_hash_unchanged':True,'output_hashes':{p.name:sha(p) for p in OUT.iterdir() if p.is_file() and p.name.startswith('NB2_') and p.name not in ['NB2_RUN_RECEIPT.json','NB2_ROBUSTNESS_REPORT.md','NB2_VALIDATION_RECEIPT.json']},'interpretation':'Post-hoc model-family sensitivity only; no original-claim validation, held-out predictive validation or phase K acceptance.'})
    save('NB2_RUN_RECEIPT.json',receipt)
    print('NB2_FINISHED',receipt['status'],flush=True)

if __name__=='__main__':
    try:main()
    except Exception as e:
        save('NB2_FAILURE_RECEIPT.json',{'checked_utc':now(),'error_type':type(e).__name__,'message':str(e),'status':'FAILED_OR_INCOMPLETE_NOT_PASS'})
        raise
