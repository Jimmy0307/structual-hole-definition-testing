"""Review saved external-validity artifacts; no fitting or raw-archive scan."""
import csv, hashlib, json, math, sys
from datetime import datetime,timezone
from pathlib import Path
sys.dont_write_bytecode=True
import numpy as np
import pandas as pd
from scipy.special import gammaln, xlogy
HERE=Path(__file__).resolve().parent; REV=HERE.parent; EXT=REV/'external_validity'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(n):return json.loads((EXT/n).read_text(encoding='utf-8'))
def save(n,o):
    assert (HERE/n).parent==HERE and n.endswith('.json')
    (HERE/n).write_text(json.dumps(o,indent=2,allow_nan=False),encoding='utf-8')
files=list(EXT.glob('*'))+[REV/'run_null_assignee.py',REV/'weighted_projection.py',
      REV/'null_assignee/NULL_MODEL_RECEIPT.json',REV/'null_assignee/MONTE_CARLO_INTERVALS.json',
      REV/'null_assignee/NULL_DRAWS.csv',REV/'projection_bias/PROJECTION_BIAS_RECEIPT.json']
before={str(p):sha(p) for p in files if p.is_file()}
run=read('RUN_RECEIPT.json'); data=pd.read_csv(EXT/'OUTCOMES_2017_BY_2016_ASSIGNEE.csv',dtype={'assignee_id':str})
models=pd.read_csv(EXT/'MODEL_COMPARISONS.csv'); coefs=pd.read_csv(EXT/'MODEL_COEFFICIENTS.csv'); transforms=pd.read_csv(EXT/'MODEL_TRANSFORMATIONS.csv')
manifest=read('SAMPLE_MANIFEST.json'); masks={}
finite=lambda cols:np.isfinite(data[cols]).all(axis=1)
base=finite(['affiliation_count_2016','degree','strength'])
masks['baseline_complete_cohort']=base
masks['P_PQ_common']=base & finite(['P','PQ'])
masks['constraint_common']=base & finite(['constraint','P','PQ'])
masks['P_positive_common']=base & data.P.gt(0) & finite(['constraint','P','Q','PQ'])
samples=[]; checks=[]
for entry in manifest:
    name=entry['sample']; d=data.loc[masks[name]]
    ids=d.assignee_id.tolist(); stored=pd.read_csv(EXT/f'SAMPLE_{name}.csv',dtype=str).assignee_id.tolist()
    idhash=hashlib.sha256(('\n'.join(ids)+'\n').encode()).hexdigest()
    samples.append({'sample':name,'n':len(d),'sample_ids_equal':ids==stored,
      'hash_matches':idhash==entry['assignee_ids_sha256'],'outcome_sum':int(d.patent_count_2017.sum()),
      'zeros':int(d.patent_count_2017.eq(0).sum()),
      'manifest_counts_match':len(d)==entry['n'] and int(d.patent_count_2017.sum())==entry['outcome_sum'] and int(d.patent_count_2017.eq(0).sum())==entry['outcome_zero_count']})
for _,r in models.iterrows():
    d=data.loc[masks[r['sample']]]; y=d.patent_count_2017.to_numpy(float)
    t=transforms.loc[(transforms['sample']==r['sample']) & (transforms.model==r['model'])]
    c=coefs.loc[(coefs['sample']==r['sample']) & (coefs.model==r['model'])]
    design={'intercept':np.ones(len(d))}; transformation_errors=[]
    for _,tr in t.iterrows():
        name=tr.term; val=np.log1p(d[name[6:]].to_numpy(float)) if name.startswith('log1p_') else d[name].to_numpy(float)
        transformation_errors.append(max(abs(val.mean()-tr['mean']),abs(val.std()-tr.population_sd)))
        if not tr.constant_omitted:design[name]=(val-tr['mean'])/tr.population_sd
    X=np.column_stack([design[name] for name in c.term]); b=c.coefficient.to_numpy(float)
    mu=np.exp(X@b); ll=float(np.sum(xlogy(y,mu)-mu-gammaln(y+1)))
    dev=float(2*np.sum(xlogy(y,y/mu)-(y-mu))); pearson=float(np.sum((y-mu)**2/mu))
    aic=-2*ll+2*X.shape[1]; baseline=models.loc[(models['sample']==r['sample']) & models.model.eq('baseline')].iloc[0]
    checks.append({'sample':r['sample'],'model':r['model'],'n':len(d),
      'rank':int(np.linalg.matrix_rank(X)),'columns':X.shape[1],'recorded_rank_matches':int(np.linalg.matrix_rank(X))==r.design_rank,
      'condition_number':float(np.linalg.cond(X)), 'max_transformation_error':max(transformation_errors,default=0),
      'loglik_abs_error':abs(ll-r.log_likelihood),'aic_abs_error':abs(aic-r.aic),
      'deviance_abs_error':abs(dev-r.deviance),'pearson_abs_error':abs(pearson-r.pearson_chi2),
      'delta_aic_abs_error':abs((r.aic-baseline.aic)-r.delta_aic_vs_same_sample_baseline),
      'pearson_ratio':pearson/(len(d)-X.shape[1]),
      'positive_outcome_predictions_sum':float(mu.sum()),
      'added_coefficient':None if r.model=='baseline' else float(c.iloc[-1].coefficient)})
null=pd.read_csv(REV/'null_assignee/NULL_DRAWS.csv')
null_receipt=json.loads((REV/'null_assignee/NULL_MODEL_RECEIPT.json').read_text(encoding='utf-8'))
W=int(null_receipt['statistics']['total_P']['observed']+3*null_receipt['statistics']['triangles']['observed'])
nullchecks={'draws':len(null),'seeds_unique':int(null.seed.nunique()),
   'wedge_constant':W,'max_P_plus_3T_minus_W':float(np.max(abs(null.total_P+3*null.triangles-W))),
   'max_transitivity_identity_error':float(np.max(abs(null.transitivity-3*null.triangles/W))),
   'note':'P, triangles and transitivity have one degree of freedom under fixed degrees; components supplies another statistic.',
   'tail_counts':{key:int((null[key]>=v['observed']).sum()) for key,v in null_receipt['statistics'].items()},
   'receipt_upper_tail_errors':{key:abs((1+(null[key]>=v['observed']).sum())/(1+len(null))-v['upper_tail_add_one']) for key,v in null_receipt['statistics'].items()},
   'nonisolated_nodes_in_receipt':null_receipt['nodes'],'all_incidence_nodes':len(data),
   'isolates_removed':int(data.degree.eq(0).sum())}
receipt_checks={n:sha(EXT/n)==v['sha256'] for n,v in run['output_files'].items() if (EXT/n).is_file()}
out={'generated_utc':datetime.now(timezone.utc).isoformat(),
 'scope':'Saved-table and source audit only. No GLM refit, network recomputation, or raw archive rescan.',
 'outcome_table':{'rows':len(data),'unique_ids':int(data.assignee_id.nunique()),
   'nonnegative_integer_outcomes':bool((data.patent_count_2017.ge(0)&data.patent_count_2017.mod(1).eq(0)).all()),
   'outcome_sum':int(data.patent_count_2017.sum()),'zeros':int(data.patent_count_2017.eq(0).sum()),
   'positive':int(data.patent_count_2017.gt(0).sum()),'affiliation_sum_2016':int(data.affiliation_count_2016.sum()),
   'future_year_field_leak':'No 2017 variable enters saved predictor design; current entity linkage remains retrospective.',
   'distinct_2017_patents':run['counts']['eligible_2017_grants_linked_to_2016_cohort'],
   'distinct_2017_patents_source':'Parent receipt and globally deduplicated sets in source; not recounted from raw archive here.'},
 'samples':samples,'models_from_saved_coefficients':checks,'null_diagnostics':nullchecks,
 'receipt_output_hash_matches':receipt_checks,
 'reviewed_source_hashes_before':before,
 'reviewed_source_changed_during_check':[p for p,h in before.items() if sha(Path(p))!=h]}
save('external_validity_null_weighted_evidence.json',out)
print(json.dumps({'sample_checks_pass':all(x['sample_ids_equal'] and x['hash_matches'] and x['manifest_counts_match'] for x in samples),
 'models_checked':len(checks),'max_aic_error':max(x['aic_abs_error'] for x in checks),
 'max_rank':max(x['rank'] for x in checks),'null_wedges':W,
 'source_changes':out['reviewed_source_changed_during_check']}))
