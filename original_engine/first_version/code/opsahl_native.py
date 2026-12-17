"""Exact multiplicity-compressed native simple 4-path/6-cycle closure."""
import csv,gzip,json,time
from collections import defaultdict
from itertools import combinations
from pathlib import Path
import pandas as pd
from metrics_v2 import native_closure_reference
BASE=Path(__file__).parent;OUT=BASE/'opsahl'
SRC=Path(r'C:\NTUST_PAPER\data\structural_hole_measurement_benchmark_20261202\pilot_2016\assignee_incidence_2016.tsv.gz')

def local(L,R,i):
    U=L[i];N=set().union(*(R[p] for p in U))-{i} if U else set()
    shared={a:U&L[a] for a in N};paths=closed=0
    for a,b in combinations(sorted(N),2):
        Sa,Sb=shared[a],shared[b];common=L[a]&L[b]
        total=len(Sa)*len(Sb)-len(Sa&Sb)
        if not common:c=0
        elif len(common)==1:
            c=total-(len(Sa)+len(Sb)-2) if common<=U else total
        elif len(common)==2:c=total-2 if common<=U else total
        else:c=total
        assert 0<=c<=total
        paths+=total;closed+=c
    return dict(four_paths=paths,closed_four_paths=closed,native_closure=closed/paths if paths else None)

def verify():
    # Exhaustive independent simple-path enumeration on all 3x3 incidences.
    pairs=[(a,b) for a in range(3) for b in range(3,6)]
    for mask in range(512):
        edges=[(a,b) for ix,(a,b) in enumerate(pairs) if mask>>ix&1];L={a:set() for a in range(3)};R={b:set() for b in range(3,6)}
        for a,b in edges:L[a].add(b);R[b].add(a)
        scored=[local(L,R,a) for a in L];ref=native_closure_reference(edges)
        assert sum(s['four_paths'] for s in scored)==ref['four_paths']
        assert sum(s['closed_four_paths'] for s in scored)==ref['closed_four_paths']
    return dict(exhaustive_incidence_matrices=512,independent_reference='explicit 5-distinct-node path enumeration',status='PASS')

def main():
    start=time.time();OUT.mkdir(exist_ok=True);oracle=verify();L=defaultdict(set);R=defaultdict(set)
    with gzip.open(SRC,'rt',newline='',encoding='utf-8') as f:
        for r in csv.DictReader(f,delimiter='\t'):L[r['entity_id']].add(r['patent_id']);R[r['patent_id']].add(r['entity_id'])
    rows=[dict(node_id=i,**local(L,R,i)) for i in sorted(L)]
    d=pd.DataFrame(rows);d.to_parquet(OUT/'ASSIGNEE_NATIVE_CLOSURE.parquet',index=False)
    total=int(d.four_paths.sum());closed=int(d.closed_four_paths.sum())
    receipt=dict(status='PASS_FULL_2016_ASSIGNEE_NATIVE_CLOSURE',nodes=len(d),valid_nodes=int(d.native_closure.notna().sum()),
                 four_paths=total,closed_four_paths=closed,global_native_closure=closed/total if total else None,
                 mean_local_closure=float(d.native_closure.mean()),oracle=oracle,elapsed_seconds=time.time()-start,
                 source='https://toreopsahl.com/tnet/two-mode-networks/clustering/; DOI10.1016/j.socnet.2011.07.001',
                 algorithm='compress distinct affiliation assignments for each unordered pair of endpoints; five distinct path nodes and a sixth closing node',
                 limitations=['primary mode assignee only; other mode not automatically equivalent','binary incidence only','native closure measures triadic closure rather than Burchard effective size'])
    (OUT/'OPSAHL_RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt),flush=True)
if __name__=='__main__':main()
