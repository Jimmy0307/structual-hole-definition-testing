"""EverettBorgatti2020 Eq4/5 published binary bounds (conjectured)."""
import json,time
from pathlib import Path
import pandas as pd
BASE=Path(__file__).parent;OUT=BASE/'normalized_constraint'

def bounds(k):
    if k==0:return None,None
    lo=1/k
    hi=(2*k-1)**2/k**3 if k<8 else ((k+1)**2*(k*k+4*k-4))/(4*k**4)
    return lo,hi

def main():
    start=time.time();OUT.mkdir(exist_ok=True)
    df=pd.read_parquet(BASE/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet')
    rows=[]
    for r in df.itertuples(index=False):
        lo,hi=bounds(r.degree)
        if r.degree<2:
            val=1.;status='SOURCE_EQ5_BOUNDARY_CONVENTION_N_0_OR_1'
        else:
            val=(r.constraint-lo)/(hi-lo);status='PUBLISHED_EQ4_CONJECTURED_BOUND_NORMALIZATION'
            assert -1e-10<=val<=1+1e-10
        rows.append(dict(node_id=r.node_id,degree=r.degree,raw_constraint=r.constraint,
                         published_min=lo,published_max_conjecture=hi,normalized_constraint_EB20=val,status=status))
    d=pd.DataFrame(rows);d.to_parquet(OUT/'ASSIGNEE_NORMALIZED_CONSTRAINT.parquet',index=False)
    checks=[]
    for n in (5,6):
        ex=pd.read_csv(BASE/'math'/f'enumeration_n{n}.csv.gz')
        for k,s in ex[ex.degree>0].groupby('degree'):
            lo,hi=bounds(int(k));mn=s.constraint.min();mx=s.constraint.max()
            assert mn>=lo-1e-10 and mx<=hi+1e-10
            checks.append(dict(graph_nodes=n,ego_degree=int(k),observed_min=mn,published_min=lo,
                               observed_max=mx,published_max_conjecture=hi))
    pd.DataFrame(checks).to_csv(OUT/'ENUMERATED_BOUND_CHECKS.csv',index=False)
    receipt=dict(status='PASS_FULL_2016_ASSIGNEE_PUBLISHED_BINARY_NORMALIZATION',nodes=len(d),
                 source='EverettBorgatti2020 DOI10.1016/j.socnet.2020.02.001 Eqs4/5; originalPDF printed53',
                 source_claim='Authors conjecture binary max; this run checks finite5/6-node cases, not universal proof',
                 raw_isolate_constraint='undefined, preserved; normalized1 is separate explicit author convention',
                 applicability='binary undirected only; do not apply these bounds to valued/directed ties',
                 elapsed_seconds=time.time()-start)
    (OUT/'NORMALIZATION_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':main()
