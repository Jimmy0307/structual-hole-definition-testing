"""Source-checked Yu2017 ISH and Burt2015 binary whole-network RSH."""
import csv,gzip,json,time
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import pandas as pd
import networkx as nx
from weighted_projection import score_weighted
BASE=Path(__file__).parent;OUT=BASE/'extended'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def rsh_reference(g,i):
    def ordered(a,b):
        if a in g[b]:return 0.
        return sum((1/len(g[b]))*(1-int(a in g[k])) for k in g[b]-{a,b})
    return sum((ordered(a,b)+ordered(b,a))/2 for a,b in combinations(g[i],2))

def rsh_fast(g,i):
    return sum(1-.5*len(g[a]&g[b])*(1/len(g[a])+1/len(g[b]))
               for a,b in combinations(g[i],2) if b not in g[a])

def main():
    start=time.time();OUT.mkdir(exist_ok=True);L=defaultdict(set);R=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):L[r['entity_id']].add(r['patent_id']);R[r['patent_id']].add(r['entity_id'])
    g={n:set().union(*(R[p] for p in ps))-{n} for n,ps in L.items()}
    W={n:{j:float(len(g[n])+len(g[j])) for j in g[n]} for n in g}
    G=nx.Graph();G.add_nodes_from(g);G.add_weighted_edges_from((n,j,w) for n,adj in W.items() for j,w in adj.items() if n<j)
    targets=sorted((n for n in g if g[n]),key=lambda n:(len(g[n]),n))[::100]
    c_ref=nx.constraint(G,nodes=targets,weight='weight');maxerr=0.
    rows=[]
    for n in sorted(g):
        ish=score_weighted(W,n)['constraint'];rsh=rsh_fast(g,n);k=len(g[n])
        if n in c_ref:
            maxerr=max(maxerr,abs(ish-c_ref[n]));assert abs(rsh-rsh_reference(g,n))<1e-10
        rows.append(dict(node_id=n,degree=k,ISH_degree_weighted_constraint=ish,
                         RSH_binary_whole_network=rsh,RSH_normalized_by_alter_pairs=rsh/(k*(k-1)/2) if k>1 else None,
                         ISH_missing_reason='isolate' if not k else '',RSH_normalized_missing_reason='degree_lt2' if k<2 else ''))
    assert maxerr<1e-10
    # Analytic fixture: leaves of a star offer no reinforcement beyond ego.
    star={0:{1,2,3},1:{0},2:{0},3:{0}};assert rsh_fast(star,0)==0
    s={0:{1,2},1:{0,3},2:{0,4},3:{1},4:{2}};assert rsh_fast(s,0)==.5
    df=pd.DataFrame(rows);df.to_parquet(OUT/'ASSIGNEE_ISH_RSH.parquet',index=False)
    receipt=dict(status='PASS_FULL_2016_ASSIGNEE_ISH_BINARY_RSH_VARIANT',nodes=len(rows),
                 source_registry='literature/FORMULA_REGISTRY.json: YU17_ISH, BURT15_RSH',
                 ISH_direction='lower degree-weighted constraint means greater importance in Yu2017',
                 RSH_boundary='binary whole-network alter neighborhoods and denominators; sociocentric variant, not ego-truncated alternative',
                 independent_ISH_library_max_error=maxerr,RSH_reference_checked_nodes=len(targets),
                 RSH_direction='higher reinforced structural-hole access; normalized by degree*(degree-1)/2',
                 elapsed_seconds=time.time()-start,
                 limitations=['binary RSH only; no weighted RSH run','source numerical examples reproduction pending','2016 assignee only'])
    (OUT/'EXTENDED_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
