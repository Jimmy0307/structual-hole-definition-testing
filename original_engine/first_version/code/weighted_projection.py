"""Burt weighted operational variants; explicit count/fractional projection."""
import csv,gzip,json,math,time
from pathlib import Path
from itertools import combinations
from collections import defaultdict,Counter
import pandas as pd
import networkx as nx

BASE=Path(__file__).parent;OUT=BASE/'projection_bias'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def score_weighted(g,node):
    N=g[node];k=len(N)
    if not k:return dict(constraint=None,effective_size=None,efficiency=None,strength=0.,size_term=None,density_term=None,hierarchy_term=None)
    sums={v:sum(g[v].values()) for v in {node,*N}}
    maxs={v:max(g[v].values()) for v in N}
    p=lambda u,v:g[u].get(v,0.)/sums[u] if sums.get(u,0) else 0.
    size=density=hier=0.;es=0.
    for j in N:
        indirect=sum(p(node,q)*p(q,j) for q in N if q in g[j])
        size+=p(node,j)**2;density+=2*p(node,j)*indirect;hier+=indirect**2
        es+=1-sum(p(node,q)*g[j].get(q,0.)/maxs[j] for q in N if q in g[j])
    return dict(constraint=size+density+hier,effective_size=es,efficiency=es/k,strength=sums[node],
                size_term=size,density_term=density,hierarchy_term=hier)

def main():
    start=time.time();OUT.mkdir(exist_ok=True);counts=Counter();fractional=Counter();nodes=set();last=None;team=[]
    def flush():
        N=sorted(set(team));nodes.update(N)
        for a,b in combinations(N,2):counts[a,b]+=1;fractional[a,b]+=1/(len(N)-1)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):
            if r['patent_id']!=last:flush();team=[];last=r['patent_id']
            team.append(r['entity_id'])
    flush();rows=[];maxerr=0.
    for variant,weights in [('count',counts),('fractional_per_patent_1_over_s_minus_1',fractional)]:
        g={v:{} for v in nodes}
        for (a,b),w in weights.items():g[a][b]=float(w);g[b][a]=float(w)
        # Independent library parity on deterministic degree-spanning nodes.
        G=nx.Graph();G.add_nodes_from(nodes);G.add_weighted_edges_from((a,b,w) for (a,b),w in weights.items())
        valid=sorted((n for n in nodes if g[n]),key=lambda n:(len(g[n]),n))
        targets=valid[::max(1,len(valid)//30)]
        cref=nx.constraint(G,nodes=targets,weight='weight');eref=nx.effective_size(G,nodes=targets,weight='weight')
        for n in targets:
            s=score_weighted(g,n);maxerr=max(maxerr,abs(s['constraint']-cref[n]),abs(s['effective_size']-eref[n]))
            assert maxerr<1e-10
        for n in sorted(nodes):rows.append(dict(node_id=n,variant=variant,degree=len(g[n]),**score_weighted(g,n)))
    df=pd.DataFrame(rows);df.to_parquet(OUT/'WEIGHTED_NODE_METRICS.parquet',index=False)
    binary=pd.read_parquet(BASE/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet').set_index('node_id')
    compare=[]
    for variant,sub in df.groupby('variant'):
        aligned=sub.set_index('node_id')
        for metric in ['constraint','effective_size','efficiency']:
            v=pd.concat([binary[metric].rename('binary'),aligned[metric].rename('weighted')],axis=1).dropna()
            compare.append(dict(variant=variant,metric=metric,n=len(v),spearman=v.binary.corr(v.weighted,method='spearman'),pearson=v.binary.corr(v.weighted)))
    pd.DataFrame(compare).to_csv(OUT/'BINARY_WEIGHTED_COMPARISON.csv',index=False)
    receipt=dict(status='PASS_FULL_2016_ASSIGNEE_WEIGHT_VARIANTS',nodes=len(nodes),edges=len(counts),
                 independent_library_parity_max_error=maxerr,elapsed_seconds=time.time()-start,
                 formulas=dict(p='w_ij/sum_x w_ix',m='w_jq/max_x w_jx',effective_size='sum_j(1-sum_q p_iq*m_jq)',constraint='sum_j(p_ij+sum_q p_iq*p_qj)^2',fractional='each pair in patent team of size s receives 1/(s-1)'),
                 denominator='distinct alters for efficiency, whole-network strength/max for p/m',
                 source='installed NetworkX structuralholes source citing Burt 2004 and Borgatti 1997; original full-text fidelity remains separately gated',
                 note='P/Q/PQ binary definitions not silently extended to weighted ties; no native two-mode claim')
    (OUT/'PROJECTION_BIAS_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':main()
