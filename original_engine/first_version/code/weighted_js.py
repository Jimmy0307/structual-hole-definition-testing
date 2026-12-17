"""Source JS26 Eq4 weighted undirected O=1, independent square reference."""
import csv,gzip,json,time
from collections import defaultdict,Counter
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
from weighted_projection import score_weighted
BASE=Path(__file__).parent;OUT=BASE/'weighted_js'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def decompose(g,i):
    N=g[i];k=len(N)
    if not k:return [None]*7
    strength={j:sum(g[j].values()) for j in {i,*N}}
    p=lambda a,b:g[a].get(b,0)/strength[a] if strength[a] else 0.
    ps=[p(i,j) for j in N];t=[1/k,k*float(np.var(ps)),0.,0.,0.,0.,0.]
    for j in N:
        mids=set(N)&set(g[j]);x={q:p(i,q)*p(q,j) for q in mids}
        t[3]+=2*p(i,j)*sum(x.values());diag=sum(v*v for v in x.values());t[4]+=diag
        quad=0.
        for q in mids:
            for r in set(g[q])&mids:
                if q<r:quad+=2*x[q]*x[r]
        t[6]+=quad;t[5]+=sum(x.values())**2-diag-quad
    return t

def reference(g,i):
    N=g[i];k=len(N)
    if not k:return [None]*7
    strength={j:sum(g[j].values()) for j in {i,*N}}
    p=lambda a,b:g[a].get(b,0)/strength[a] if strength[a] else 0.
    ps=[p(i,j) for j in N];t=[1/k,k*np.var(ps),0.,0.,0.,0.,0.]
    for j in N:
        for q in N:
            if j==q:continue
            t[3]+=2*p(i,j)*p(i,q)*p(q,j);t[4]+=(p(i,q)*p(q,j))**2
            for r in N:
                if r==j or r==q:continue
                term=p(i,q)*p(q,j)*p(i,r)*p(r,j)
                t[6 if r in g[q] else 5]+=term
    return t

def main():
    start=time.time();OUT.mkdir(exist_ok=True);by=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):by[r['patent_id']].add(r['entity_id'])
    g={n:{} for ns in by.values() for n in ns};W=Counter()
    for ns in by.values():
        for a,b in combinations(sorted(ns),2):W[a,b]+=1
    for (a,b),w in W.items():g[a][b]=g[b][a]=w
    rows=[];maxsum=maxparity=0.;checks=0
    for idx,i in enumerate(sorted(g)):
        t=decompose(g,i);c=score_weighted(g,i)['constraint']
        if c is not None:
            maxsum=max(maxsum,abs(sum(t)-c))
            if idx%40==0 and len(g[i])<100:
                ref=reference(g,i);maxparity=max(maxparity,max(abs(a-b) for a,b in zip(t,ref)));checks+=1
        rows.append(dict(node_id=i,degree=len(g[i]),constraint=c,**{f't{n+1}':v for n,v in enumerate(t)}))
    assert maxsum<1e-10 and maxparity<1e-10
    d=pd.DataFrame(rows);d.to_parquet(OUT/'WEIGHTED_JS_NODE_LEVEL.parquet',index=False)
    covrows=[];shares=[]
    for label,s in [('nonisolates',d[d.degree>0]),('degree_ge2',d[d.degree>=2])]:
        cov=s[[f't{i}' for i in range(1,8)]].cov(ddof=0);vc=float(s.constraint.var(ddof=0))
        assert abs(cov.to_numpy().sum()-vc)<1e-10
        for a in cov:
            for b in cov:
                covrows.append(dict(population=label,n=len(s),term_a=a,term_b=b,covariance=cov.loc[a,b],variance_constraint=vc))
            contribution=float(cov[a].sum())
            shares.append(dict(population=label,n=len(s),term=a,cov_term_constraint=contribution,share=contribution/vc if vc else None))
    pd.DataFrame(covrows).to_csv(OUT/'WEIGHTED_FULL_COVARIANCE.csv',index=False)
    pd.DataFrame(shares).to_csv(OUT/'WEIGHTED_VARIANCE_ATTRIBUTION.csv',index=False)
    r=dict(status='PASS_FULL_2016_ASSIGNEE_COUNT_WEIGHTED_JS_O_EQUALS_1',nodes=len(d),independent_reference_nodes=checks,
           max_reconstruction_error=maxsum,max_term_parity_error=maxparity,elapsed_seconds=time.time()-start,
           source='JS26 Equation4,source-checked registry; no nonunit organization O; population covariance identity')
    (OUT/'WEIGHTED_JS_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
if __name__=='__main__':main()
