"""Burchard & Cornwell 2018 Eqs6–8 binary ego-conditioned variant.

Source SHA/locators are in literature/FORMULA_REGISTRY.json. Node-level sum
of dyadic constraints and efficiency are labelled derived, not paper equations.
"""
import csv,gzip,json,time
from pathlib import Path
from collections import defaultdict,Counter
from itertools import combinations
import pandas as pd
BASE=Path(__file__).parent;OUT=BASE/'native_two_mode'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def reference(L,R,ego):
    # Explicit edge enumeration inside the ego affiliation boundary.
    U=L[ego];N=set().union(*(R[p] for p in U))-{ego} if U else set()
    if not N:return dict(same_class_contacts=0,effective_size_native=0.,redundancy_sum=0.,efficiency_derived=None,constraint_sum_derived=None)
    redundancy=[];dyads=[];denom=sum(len(R[p])>1 for p in U)
    for j in N:
        gamma_j=set()
        for p in U:
            if j in R[p]:gamma_j.update(R[p]-{j})
        redundancy.append(len(N&gamma_j)/len(N))
        dyads.append((len(U&L[j])/denom)**2)
    es=len(N)-sum(redundancy)
    return dict(same_class_contacts=len(N),effective_size_native=es,redundancy_sum=sum(redundancy),efficiency_derived=es/len(N),constraint_sum_derived=sum(dyads))

def optimized(L,R,ego):
    local=defaultdict(set);shared=Counter();denom=0
    for p in L[ego]:
        team=R[p]-{ego}
        if team:denom+=1
        for j in team:local[j];shared[j]+=1
        for a,b in combinations(sorted(team),2):local[a].add(b);local[b].add(a)
    k=len(local);red=sum(map(len,local.values()))/k if k else 0.;es=k-red
    return dict(same_class_contacts=k,effective_size_native=es,redundancy_sum=red,
                efficiency_derived=es/k if k else None,
                constraint_sum_derived=sum((v/denom)**2 for v in shared.values()) if denom else None)

def fixture_check():
    L={'e':{'p','q'},'a':{'p','r'},'b':{'p'},'c':{'q','r'},'d':{'q'},'solo':{'s'}}
    R=defaultdict(set)
    for a,ps in L.items():
        for p in ps:R[p].add(a)
    # External patent r(a,c) is outside e's affiliation boundary.
    s=reference(L,R,'e');assert s['effective_size_native']==3
    assert s['constraint_sum_derived']==1
    assert reference(L,R,'solo')['effective_size_native']==0
    for n in L:assert reference(L,R,n)==optimized(L,R,n)
    # Paper Fig3 text: one isolated contact plus a pair of redundant alters.
    L2={'i':{'x','y'},'j':{'x'},'k':{'y'},'l':{'y'}};R2=defaultdict(set)
    for a,ps in L2.items():
        for p in ps:R2[p].add(a)
    assert reference(L2,R2,'i')['effective_size_native']==3-2/3
    return dict(status='PASS',external_affiliation_exclusion=True,isolated_same_class_ES=0,
                figure3_expected_ES=3-2/3,independence='explicit set intersections vs local pair accumulation')

def main():
    start=time.time();OUT.mkdir(exist_ok=True);fixtures=fixture_check();L=defaultdict(set);R=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):L[r['entity_id']].add(r['patent_id']);R[r['patent_id']].add(r['entity_id'])
    rows=[];checked=0
    for idx,n in enumerate(sorted(L)):
        s=optimized(L,R,n)
        if idx%100==0 or s['same_class_contacts']>=20:
            ref=reference(L,R,n)
            for key in ref:
                assert (ref[key] is None and s[key] is None) or abs(ref[key]-s[key])<1e-10
            checked+=1
        rows.append(dict(node_id=n,affiliations=len(L[n]),**s))
    df=pd.DataFrame(rows);df.to_parquet(OUT/'ASSIGNEE_NATIVE_NODE_METRICS.parquet',index=False)
    binary=pd.read_parquet(BASE/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet')[['node_id','effective_size','degree']]
    compare=df.merge(binary,on='node_id',validate='one_to_one');valid=compare.dropna(subset=['effective_size'])
    compare['native_minus_binary_ES']=compare.effective_size_native-compare.effective_size
    compare.to_csv(OUT/'NATIVE_VS_BINARY_PROJECTION.csv.gz',index=False)
    receipt=dict(status='PASS_FULL_2016_ASSIGNEE_BINARY_NATIVE_EQ6_EQ7',nodes=len(df),
                 same_class_contacts_positive=int((df.same_class_contacts>0).sum()),independent_reference_nodes=checked,fixtures=fixtures,
                 covariance_scope='not applicable: native measure has its own construct',
                 source='BurchardCornwell2018 original Eqs6–8; PDF SHA568a0a83c08858e99836578113b41ebeac5f7884f7a657f34b7fd3f499111a8e',
                 formula_boundary='same-mode neighborhoods inside ego original affiliation boundary; opposite-class pendants excluded from Eq8 denominator',
                 derived_variants='efficiency=ES/number same-class contacts; sum of Eq8 dyadic constraints explicitly analyst-derived',
                 elapsed_seconds=time.time()-start,
                 projection_comparison=dict(n=len(valid),spearman=valid.effective_size_native.corr(valid.effective_size,method='spearman'),
                    unequal_ES_nodes=int((abs(valid.effective_size_native-valid.effective_size)>1e-10).sum())),
                 limitations=['assignee only,2016 only','weighted native Eqs9–10 not computed','Figure3 textual reproduction is partial,not full paper empirical reproduction'])
    (OUT/'NATIVE_TWO_MODE_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
