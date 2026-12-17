"""BeyondConstraint26 AppendixB shortest-bypass quality; all assignee nodes."""
import csv,gzip,json,time
from pathlib import Path
from collections import defaultdict,deque,Counter
from itertools import combinations
import pandas as pd
BASE=Path(__file__).parent;OUT=BASE/'bypass'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def bfs(g,start,ego,targets):
    distance={start:0};Q=deque([start]);remain=set(targets)
    while Q and remain:
        u=Q.popleft()
        for v in g[u]:
            if v==ego or v in distance:continue
            distance[v]=distance[u]+1;remain.discard(v);Q.append(v)
    return {v:distance.get(v) for v in targets}

def score(g,ego):
    N=sorted(g[ego]);hist=Counter();count=0
    for idx,a in enumerate(N):
        targets=set(N[idx+1:])-g[a]
        if not targets:continue
        ds=bfs(g,a,ego,targets)
        for d in ds.values():hist[d]+=1;count+=1
    r=dict(P=count,disconnected_gaps=hist.get(None,0),reachable_gaps=count-hist.get(None,0))
    for rho in [.25,.5,.75]:
        value=sum(n*(1-rho**(d-1) if d is not None else 1) for d,n in hist.items())
        r[f'PQ_bypass_rho_{rho}']=value;r[f'Q_bypass_rho_{rho}']=value/count if count else None
    return r,hist

def main():
    start=time.time();OUT.mkdir(exist_ok=True);L=defaultdict(set);R=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):L[r['entity_id']].add(r['patent_id']);R[r['patent_id']].add(r['entity_id'])
    g={n:set().union(*(R[p] for p in ps))-{n} for n,ps in L.items()};rows=[];histall=Counter()
    for idx,n in enumerate(sorted(g)):
        s,h=score(g,n);histall.update(h);rows.append(dict(node_id=n,**s))
        if idx%5000==0:print(json.dumps(dict(nodes=idx,seconds=time.time()-start)),flush=True)
    d=pd.DataFrame(rows);source=pd.read_parquet(BASE/'assignee_2016'/'NODE_LEVEL_METRIC_COMPARISON.parquet').set_index('node_id')
    assert (d.set_index('node_id').P==source.loc[d.node_id,'P']).all()
    # Distinct independent shortest-path library reference for selected egos.
    import networkx as nx
    G=nx.Graph(g);checked=0
    for node in [n for n in sorted(g) if len(g[n])>=2][::100]:
        U=G.copy();U.remove_node(node);expected=Counter()
        for a,b in combinations(g[node],2):
            if b in g[a]:continue
            try:dist=nx.shortest_path_length(U,a,b)
            except nx.NetworkXNoPath:dist=None
            expected[dist]+=1
        assert expected==score(g,node)[1];checked+=1
    d.to_parquet(OUT/'ASSIGNEE_SHORTEST_BYPASS_QUALITY.parquet',index=False)
    r=dict(status='PASS_FULL_2016_ASSIGNEE_EXACT_SHORTEST_BYPASS',nodes=len(d),eligible_ego_gap_count=sum(histall.values()),
           distance_histogram={str(k):v for k,v in histall.items()},rho_grid=[.25,.5,.75],
           source='BCON26_shortest_bypass verified AppendixB formula q=1-rho^(distance-1),q=1 if disconnected',
           independent_library_checked_egos=checked,elapsed_seconds=time.time()-start,
           boundary='whole2016assignee graph minus ego; no distance truncation; not inventor/CPC/citation')
    (OUT/'BYPASS_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
if __name__=='__main__':main()
