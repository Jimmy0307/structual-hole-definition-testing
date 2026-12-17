"""Synthetic calculation checks only; never an empirical assignee result."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

import run_comparison as m


def main():
    out=m.ROOT/'validation'
    out.mkdir(exist_ok=True)
    checks=[]
    def check(name,condition):
        if not bool(condition):
            raise AssertionError(name)
        checks.append(dict(check=name,status='PASS_SYNTHETIC'))
    x=np.array([5.,4.,4.,1.])
    w,_,_,_,_=m.top_membership(x,2)
    check('fractional_tie_membership',np.allclose(w,[1,.5,.5,0]))
    check('fractional_tie_membership_sums_to_k',np.isclose(w.sum(),2))
    tied=m.overlap(np.zeros(20),np.zeros(20),.1)
    check('all_tied_overlap_equals_k_over_n',np.isclose(tied['tie_expected_overlap_at_k'],.1))
    check('inclusive_tie_inflation_visible',tied['a_inclusive_n']==20 and tied['k']==2)
    check('constant_correlation_explicit',m.coefficient(np.zeros(10),np.arange(10),'pearson')[1]=='UNDEFINED_CONSTANT')
    check('empty_correlation_explicit',m.coefficient([],[],'spearman')[1]=='INSUFFICIENT_N_LT_3')
    check('kendall_tau_b_identical_ties',np.isclose(m.coefficient(x,x,'kendall_tau_b')[0],1))
    rng=np.random.default_rng(19)
    n=20
    terms=[f'term_{i}' for i in range(7)]
    z=rng.normal(size=(n,7))
    weights=[1,-1,2,.5,-2,1,3]
    f=pd.DataFrame(z,columns=terms)
    f['C']=3+z@weights
    f['node']=np.arange(n)
    # Four isolates, four dyads, two triangles, and one dyad = 20 nodes.
    f['component']=[0,1,2,3,4,4,5,5,6,6,7,7,8,8,8,9,9,9,10,10]
    sizes=f.groupby('component').size()
    f['degree']=f.component.map(sizes)-1
    f['P']=(f.node%3==0).astype(float)
    f['adjusted_a']=np.arange(n,dtype=float)
    f['adjusted_b']=-np.arange(n,dtype=float)
    f.loc[0,'adjusted_a']=np.nan
    f['ego_betweenness']=(f.node%4).astype(float)
    identity,cov=m.covariance_identity(f,terms,weights,'C',3,'synthetic')
    check('signed_seven_term_pointwise_and_variance_identity',identity[0]['status']=='PASS')
    check('seven_by_seven_cells',len(cov)==49)
    altered=f.copy();altered.loc[0,'C']+=1
    check('identity_detects_failure',m.covariance_identity(altered,terms,weights,'C',3,'synthetic')[0][0]['status']=='FAIL_IDENTITY')
    source=out/'SYNTHETIC_ONLY.parquet'
    f.to_parquet(source,index=False)
    protocol=out/'SYNTHETIC_ONLY_PROTOCOL.md'
    protocol.write_text('Synthetic validation fixture only. Not the actual parent protocol amendment.\n',encoding='utf-8')
    cfg=dict(source=str(source),protocol_amendment=str(protocol),protocol_reviewed=True,
             node_id_column='node',degree_column='degree',component_column='component',P_column='P',C_column='C',
             C_constant=3,terms=terms,term_weights=weights,
             metrics=dict(adjusted_a='higher',adjusted_b='higher'),
             degree_adjusted_metrics=['adjusted_a','adjusted_b'],
             expected_counts=dict(all_nodes=n,nonisolates=16,P_positive=7))
    result=m.run(cfg,out/'SYNTHETIC_OUTPUTS')
    check('synthetic_end_to_end_completed',result['status']=='COMPLETE_DESCRIPTIVE')
    check('source_hash_preserved',result['source_unchanged'])
    check('ego_betweenness_auto_included',result['ego_betweenness_status']=='INCLUDED')
    r=pd.read_csv(out/'SYNTHETIC_OUTPUTS'/'population_correlations.csv')
    all_primary=r[(r.population=='all')&(r.denominator_mode=='common_all_metrics_sensitivity')]
    check('common_denominator_identical_across_pairs',all_primary.n_valid.nunique()==1 and all_primary.n_valid.iloc[0]==19)
    check('pairwise_denominator_is_separate',20 in r[(r.population=='all')&(r.denominator_mode=='pairwise_finite_primary')].n_valid.values)
    ci=pd.read_csv(out/'SYNTHETIC_OUTPUTS'/'component_bootstrap_CIs.csv')
    check('all_bootstrap_estimands_200_draws',(ci.attempted_draws==200).all())
    check('bootstrap_primary_and_common_correlations_present',
          {'pairwise_finite_primary_correlation','common_all_metrics_sensitivity_correlation'}.issubset(set(ci.estimand)))
    reversals=pd.read_csv(out/'SYNTHETIC_OUTPUTS'/'rank_reversal_examples.csv')
    check('strict_rank_reversals_exported',len(reversals)>0)
    one=f[f.component==8]
    one_ci=m.bootstrap(one,cfg,'single_component_synthetic',np.random.default_rng(m.SEED))
    check('single_component_not_identifiable',all(r['status']=='NOT_IDENTIFIABLE_LT_2_COMPONENTS' for r in one_ci))
    report=dict(status='PASS_SYNTHETIC_ONLY',empirical_validation=False,checks=checks,
                implementation_sha256=m.digest(Path(m.__file__)))
    m.write_json(out/'validation_report.json',report)
    pd.DataFrame(checks).to_csv(out/'validation_checks.csv',index=False)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
