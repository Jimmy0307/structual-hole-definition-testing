"""Declared degree-preserving assignee null; diagnostic finite Monte Carlo."""
import csv,gzip,json,time
from collections import defaultdict
from pathlib import Path
from itertools import combinations
import numpy as np
import networkx as nx
BASE=Path(__file__).parent;OUT=BASE/'null_assignee';SEED=20261203;DRAWS=100
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def main():
    start=time.time();OUT.mkdir(exist_ok=True);G=nx.Graph();last=None;members=[]
    def flush():
        G.add_nodes_from(members);G.add_edges_from(combinations(members,2))
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):
            if r['patent_id']!=last:flush();members=[];last=r['patent_id']
            members.append(r['entity_id'])
    flush();G.remove_nodes_from(list(nx.isolates(G)));degrees=dict(G.degree());m=G.number_of_edges()
    def summarize(H):
        triangles=nx.triangles(H);open_pairs=sum(d*(d-1)//2-triangles[n] for n,d in H.degree())
        return dict(total_P=open_pairs,triangles=sum(triangles.values())//3,transitivity=nx.transitivity(H),components=nx.number_connected_components(H))
    observed=summarize(G);samples=[];H=G.copy()
    for draw in range(DRAWS):
        swaps=(10 if draw==0 else 2)*m
        t0=time.time();nx.double_edge_swap(H,nswap=swaps,max_tries=swaps*100,seed=SEED+draw)
        assert dict(H.degree())==degrees
        row=dict(draw=draw,seed=SEED+draw,accepted_swaps=swaps,seconds=time.time()-t0,**summarize(H));samples.append(row)
        if (draw+1)%20==0:print(json.dumps(dict(draws=draw+1,seconds=time.time()-start)),flush=True)
    with (OUT/'NULL_DRAWS.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=samples[0]);w.writeheader();w.writerows(samples)
    stats={}
    for key in observed:
        vals=np.array([r[key] for r in samples],dtype=float)
        p=(1+sum(vals>=observed[key]))/(DRAWS+1)
        stats[key]=dict(observed=observed[key],null_mean=float(vals.mean()),null_sd=float(vals.std()),upper_tail_add_one=p,
                        monte_carlo_se_approx=float(np.sqrt(p*(1-p)/(DRAWS+1))),lag1_autocorrelation=float(np.corrcoef(vals[:-1],vals[1:])[0,1]) if vals.std() else None)
    receipt=dict(status='PASS_FULL_GRAPH_DIAGNOSTIC_NULL',seed=SEED,draws=DRAWS,nodes=G.number_of_nodes(),edges=m,
                 null='simple undirected degree-preserving double-edge swaps; one Markov chain',preserved='node identities and exact binary degree',
                 randomized='edge endpoints, components, affiliations, weights, community structure',
                 not_preserved='patent hyperedges: this null supports projected-topology questions only',
                 burnin_accepted_swaps=10*m,spacing_accepted_swaps=2*m,
                 mixing='lag1 diagnostics only; finite chain does not prove mixing',
                 selection='whole-graph statistics; no top-k selected-node inference',
                 test_family='4 diagnostic one-sided upper-tail tests; p-values exploratory, no hypothesis claim; no family significance reported',
                 statistics=stats,elapsed_seconds=time.time()-start)
    (OUT/'NULL_MODEL_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
