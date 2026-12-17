"""Binary incidence degree-preserving swaps; projected topology diagnostic."""
import csv,gzip,json,random,time
from pathlib import Path
from collections import Counter,defaultdict
from itertools import combinations
import networkx as nx
import pandas as pd
BASE=Path(__file__).parent;OUT=BASE/'null_bipartite';SEED=20261203;DRAWS=100
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def summarize(teams):
    W=Counter()
    for team in teams:
        if len(team)>1:W.update(combinations(sorted(team),2))
    G=nx.Graph();G.add_edges_from(W)
    tris=nx.triangles(G);triples=sum(d*(d-1)//2 for _,d in G.degree())
    return dict(projected_edges=len(W),projected_nonisolates=len(G),triangles=sum(tris.values())//3,
                P_sum=triples-sum(tris.values()),transitivity=nx.transitivity(G))

def main():
    start=time.time();OUT.mkdir(exist_ok=True);by=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):by[r['patent_id']].add(r['entity_id'])
    teams=[sorted(by[k]) for k in sorted(by)];sets=[set(t) for t in teams]
    before=Counter(n for t in teams for n in t);sizes=[len(t) for t in teams];E=sum(sizes)
    protocol=dict(seed=SEED,draws=DRAWS,burnin_proposals=10*E,spacing_proposals=E,
                  proposal='uniform patent row pair, uniform occupied slot in each row; swap if neither makes duplicate',
                  preserved='each patent team size; each assignee patent-affiliation count; binary incidence; zero patent rows fixed implicitly',
                  not_preserved='projected node degree/strength, community structure, temporal/field constraints',
                  interpretation='within2016 affiliation null; no candidate selection; mixing assessed descriptively only')
    (OUT/'NULL_PROTOCOL.json').write_text(json.dumps(protocol,indent=2))
    rng=random.Random(SEED);rows=[];obs=summarize(teams);accepted=0;proposed=0;nr=len(teams)
    for draw in range(DRAWS):
        attempts=10*E if draw==0 else E;acc=0
        for _ in range(attempts):
            a=rng.randrange(nr);b=rng.randrange(nr)
            if a==b:continue
            ia=rng.randrange(len(teams[a]));ib=rng.randrange(len(teams[b]));x=teams[a][ia];y=teams[b][ib]
            if y in sets[a] or x in sets[b]:continue
            sets[a].remove(x);sets[a].add(y);sets[b].remove(y);sets[b].add(x)
            teams[a][ia]=y;teams[b][ib]=x;acc+=1
        accepted+=acc;proposed+=attempts
        row=dict(draw=draw,proposals=attempts,accepted=acc,**summarize(teams));rows.append(row)
        if (draw+1)%20==0:
            pd.DataFrame(rows).to_csv(OUT/'DRAW_CHECKPOINT.csv',index=False)
            print(json.dumps(dict(draws=draw+1,seconds=time.time()-start)),flush=True)
    assert Counter(n for t in teams for n in t)==before and [len(t) for t in teams]==sizes
    pd.DataFrame(rows).to_csv(OUT/'NULL_DRAWS.csv',index=False)
    stats={}
    for key,observed in obs.items():
        v=pd.Series([r[key] for r in rows],dtype=float)
        stats[key]=dict(observed=observed,null_mean=float(v.mean()),null_sd=float(v.std()),
                        lag1_autocorrelation=float(v.autocorr(1)) if v.nunique()>1 else None)
    r=dict(status='PASS_FULL_INCIDENCE_DIAGNOSTIC_NULL',protocol=protocol,draws=DRAWS,
           accepted=accepted,proposed=proposed,acceptance=accepted/proposed,margins_exactly_verified=True,
           statistics=stats,elapsed_seconds=time.time()-start,
           note='Finite dependent chain, no mixing proof. No p-value/hypothesis-selection claim; preserves hyperedge structure absent from projected-degree null.')
    (OUT/'BIPARTITE_NULL_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
if __name__=='__main__':main()
