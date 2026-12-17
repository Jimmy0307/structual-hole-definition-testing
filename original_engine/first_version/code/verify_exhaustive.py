import csv, gzip, json, time, math
from pathlib import Path
from itertools import combinations
import networkx as nx
from metrics_v2 import score, native_closure_reference

OUT=Path(__file__).parent/'math'

def run():
    OUT.mkdir(exist_ok=True)
    start=time.time(); records=[]; examples=[]
    for n in (5,6):
        edges=list(combinations(range(n),2)); maxc=maxes=maxjs=0.; monotonic=0
        t0=time.time()
        with gzip.open(OUT/f'enumeration_n{n}.csv.gz','wt',newline='') as f:
            w=None
            for mask in range(1<<len(edges)):
                g={x:set() for x in range(n)}
                for bit,(a,b) in enumerate(edges):
                    if mask>>bit&1: g[a].add(b);g[b].add(a)
                s=score(g,0)
                G=nx.Graph(g)
                refc=nx.constraint(G,nodes=[0])[0]
                refe=nx.effective_size(G,nodes=[0])[0]
                if s['degree']:
                    maxc=max(maxc,abs(s['constraint']-refc));maxes=max(maxes,abs(s['effective_size']-refe))
                    assert abs(s['effective_size']-(1+2*s['P']/s['degree']))<1e-12
                    err=abs(sum(s[f'js{j}'] for j in range(1,8))-s['constraint']);maxjs=max(maxjs,err)
                    assert maxc<1e-12 and maxes<1e-12 and maxjs<1e-12
                else: assert math.isnan(refc) and math.isnan(refe)
                # Relabel invariance independent of enumeration mask ordering.
                rev={n-1-a:{n-1-b for b in bs} for a,bs in g.items()}
                srev=score(rev,n-1)
                for key in s:
                    assert (s[key] is None and srev[key] is None) or abs(s[key]-srev[key])<1e-12
                # Every non-ego missing edge: P and PQ cannot increase.
                for a,b in combinations(range(1,n),2):
                    if b in g[a]: continue
                    g[a].add(b);g[b].add(a);changed=score(g,0);g[a].remove(b);g[b].remove(a)
                    assert changed['P']<=s['P'] and changed['PQ']<=s['PQ']+1e-12
                    if s['constraint'] is not None and changed['constraint']<s['constraint']-1e-12:
                        monotonic+=1
                        if len(examples)<15: examples.append(dict(n=n,mask=mask,added_edge=[a,b],before=s,after=changed))
                row=dict(n=n,mask=mask,**s)
                if w is None:w=csv.DictWriter(f,fieldnames=list(row));w.writeheader()
                w.writerow(row)
        records.append(dict(n=n,graphs=1<<len(edges),focal_node=0,networkx_constraint_max_error=maxc,
                            networkx_es_max_error=maxes,js_sum_max_error=maxjs,
                            constraint_decreases_on_nonego_edge_additions=monotonic,seconds=time.time()-t0))
        print(json.dumps(records[-1]),flush=True)
    # Independent known native bipartite fixtures, unlike legacy 4-cycle code.
    six=[('a','x'),('b','x'),('b','y'),('c','y'),('c','z'),('a','z')]
    assert native_closure_reference(six)['closure']==1
    four=[('a','x'),('a','y'),('b','x'),('b','y')]
    assert native_closure_reference(four)['four_paths']==0
    result=dict(status='PASS_FULL_ENUMERATION_RESTRICTED_BINARY_UNDIRECTED',records=records,
                elapsed_seconds=time.time()-start,independent_reference='NetworkX constraint/effective_size; explicit graph fixtures for native closure',
                scope='focal node 0 in every labelled 5/6-node graph; O=1; no weighted/directed claims')
    (OUT/'EXHAUSTIVE_RECEIPT.json').write_text(json.dumps(result,indent=2))
    (OUT/'COUNTEREXAMPLE_REGISTRY.json').write_text(json.dumps(examples,indent=2))
    return result

if __name__=='__main__':run()
