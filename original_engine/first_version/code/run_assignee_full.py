import csv,gzip,json,time,hashlib,platform
from pathlib import Path
from collections import Counter,defaultdict
from itertools import combinations
import numpy as np
import pandas as pd
import networkx as nx
from scipy import stats
from metrics_v2 import score

BASE=Path(__file__).resolve().parent
SOURCE=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')
OUT=BASE/'assignee_2016'

def sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
    return h.hexdigest()

def main():
    OUT.mkdir(exist_ok=True); t0=time.time()
    graph=defaultdict(set);weights=Counter();aff=Counter();sizes=Counter();ai=set()
    current=None;entities=[]
    def flush():
        if not entities:return
        unique=sorted(set(entities));sizes[len(unique)]+=1
        for a in unique:graph[a];aff[a]+=1
        for a,b in combinations(unique,2):graph[a].add(b);graph[b].add(a);weights[a,b]+=1
    nrows=duplicates=0
    with gzip.open(SOURCE,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):
            if r['patent_id']!=current:flush();entities=[];current=r['patent_id']
            if r['entity_id'] in entities:duplicates+=1
            entities.append(r['entity_id']);nrows+=1
            if r['population']=='AI_DECISION':ai.add(r['entity_id'])
    flush(); G=nx.Graph(graph);strength=Counter()
    for (a,b),w in weights.items():strength[a]+=w;strength[b]+=w
    comps=sorted(nx.connected_components(G),key=len,reverse=True)
    component={node:idx for idx,c in enumerate(comps) for node in c}
    noniso=G.subgraph([n for n in G if G.degree(n)>0]).copy()
    # Unnormalized exact BC: isolates do not change geodesic path shares.
    bc=nx.betweenness_centrality(noniso,normalized=False)
    art=set(nx.articulation_points(G)); bridge_count=len(list(nx.bridges(G)))
    result=[]
    for node in sorted(graph):
        s=score(graph,node)
        row=dict(node_id=node,network='assignee_joint_ownership_proxy_binary',window='2016',
                 component=component[node],strength=strength[node],affiliation_count=aff[node],
                 AI_DECISION_member=node in ai,**s)
        row['global_betweenness_raw']=bc.get(node,0.)
        row['articulation']=node in art
        row['constraint_valid']=s['degree']>0
        row['Q_valid']=s['P']>0
        row['constraint_missing_reason']='isolate' if not s['degree'] else ''
        row['Q_missing_reason']='P_zero' if not s['P'] else ''
        result.append(row)
    df=pd.DataFrame(result)
    df.to_parquet(OUT/'NODE_LEVEL_METRIC_COMPARISON.parquet',index=False)
    df.to_csv(OUT/'NODE_LEVEL_METRIC_COMPARISON.csv.gz',index=False)
    d=df.degree; m=len(weights);n=len(graph)
    diag=dict(nodes=n,edges=m,isolates=int((d==0).sum()),degree1=int((d==1).sum()),degree_ge2=int((d>=2).sum()),
              P_positive=int((df.P>0).sum()),constraint_valid=int(df.constraint.notna().sum()),Q_valid=int(df.Q.notna().sum()),
              components=len(comps),largest_component=len(comps[0]),density=nx.density(G),
              articulation_nodes=len(art),bridges=bridge_count,duplicate_incidence_rows=duplicates,incidence_rows=nrows,
              patent_team_size_counts=dict(sizes),projected_weight_sum=sum(weights.values()),
              clustering_mean_all=nx.average_clustering(G),clustering_mean_degree_ge2=float(df.loc[d>=2,'closure'].mean()))
    (OUT/'NETWORK_DIAGNOSTICS.json').write_text(json.dumps(diag,indent=2))
    pd.DataFrame([dict(year=2016,**{k:v for k,v in diag.items() if not isinstance(v,dict)})]).to_parquet(OUT/'NETWORK_DIAGNOSTICS_BY_YEAR.parquet',index=False)
    # Population covariance identity, preserve all off-diagonal and negative terms.
    varrows=[]
    for label,sub in [('nonisolates',df[df.degree>0]),('degree_ge2',df[df.degree>=2]),('P_positive',df[df.P>0])]:
        C=sub.constraint.to_numpy(); variance=float(np.var(C))
        for j in range(1,8):
            term=sub[f'js{j}'].to_numpy();cov=float(np.mean((term-term.mean())*(C-C.mean())))
            varrows.append(dict(population=label,n=len(sub),term=f'js{j}',variance_constraint=variance,
                                covariance_term_constraint=cov,share=cov/variance if variance else None,
                                attribution_status='COVARIANCE_IDENTITY_O_EQUALS_1; original_paper_convention_pending'))
    pd.DataFrame(varrows).to_csv(OUT/'CONSTRAINT_VARIANCE_DECOMPOSITION.csv',index=False)
    fields=['degree','constraint','effective_size','efficiency','P','Q','PQ','global_betweenness_raw']
    corr=[];overlap=[]
    for a,b in combinations(fields,2):
        valid=df[[a,b]].dropna();na=len(valid)
        if na<2 or valid[a].nunique()<2 or valid[b].nunique()<2:continue
        corr.append(dict(a=a,b=b,n=na,pearson=valid[a].corr(valid[b]),spearman=valid[a].corr(valid[b],method='spearman'),kendall_tau_b=stats.kendalltau(valid[a],valid[b]).statistic,population='pairwise_valid_all_nodes'))
        for percent in (.01,.05,.10):
            k=max(1,int(np.ceil(percent*na))); sets=[]
            for field in (a,b):
                v=-valid[field] if field=='constraint' else valid[field]
                cutoff=v.nlargest(k).min();sets.append(set(valid.index[v>=cutoff]))
            overlap.append(dict(a=a,b=b,percent=percent,n=na,k=k,selected_a=len(sets[0]),selected_b=len(sets[1]),jaccard=len(sets[0]&sets[1])/len(sets[0]|sets[1]),ties='include_all_boundary',direction='constraint_reversed_others_high'))
    pd.DataFrame(corr).to_csv(OUT/'CROSS_METHOD_CORRELATIONS.csv',index=False)
    pd.DataFrame(overlap).to_csv(OUT/'TOP_K_OVERLAP_MATRIX.csv',index=False)
    # Within-degree rank relations separate count from volume.
    conditional=[]
    for degree,sub in df[df.degree>=2].groupby('degree'):
        if len(sub)<3:continue
        for a,b in [('P','effective_size'),('P','PQ'),('constraint','Q')]:
            v=sub[[a,b]].dropna()
            if len(v)>2 and all(v[c].nunique()>1 for c in (a,b)):
                conditional.append(dict(degree=degree,n=len(v),a=a,b=b,spearman=v[a].corr(v[b],method='spearman')))
    pd.DataFrame(conditional).to_csv(OUT/'DEGREE_CONDITIONAL_CORRELATIONS.csv',index=False)
    receipt=dict(status='PASS_FULL_BINARY_ASSIGNEE_CORE_SUBSET',nodes=n,edges=m,
                 measures='binary Burt constraint/ES/efficiency/redundancy/hierarchy, restricted O=1 seven terms, P/Q/PQ/exclusive, exact raw BC, articulation/bridges',
                 elapsed_seconds=time.time()-t0,source=str(SOURCE),source_sha256=sha(SOURCE),
                 python=platform.python_version(),networkx=nx.__version__,
                 max_js_reconstruction_error=float((df[[f'js{j}' for j in range(1,8)]].sum(axis=1,min_count=1)-df.constraint).abs().max()),
                 limitations=['not all 12 method families','not inventor/CPC/citation full benchmark','binary O=1 only','source release identity unverified','2016 only'])
    (OUT/'EXECUTION_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt),flush=True)

if __name__=='__main__':main()
