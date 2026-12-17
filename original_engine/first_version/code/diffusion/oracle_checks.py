"""Independent small-network source-equation and edge-cut oracles."""
from itertools import combinations
import json
from pathlib import Path
import time

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from scipy import sparse

from his_core import optimized_step,reference_step,reference_score,subset_terms,solve,maxd_partition_objective,maxd_greedy

ROOT=Path(__file__).resolve().parent


def adjacency(n,edges):
    row=[u for u,v in edges]+[v for u,v in edges]
    col=[v for u,v in edges]+[u for u,v in edges]
    return sparse.csr_matrix((np.ones(len(row),dtype=np.int32),(row,col)),shape=(n,n))


def exhaustive_min_cut(n,edges,partition,removed):
    """Enumerate actual deleted edge subsets and resulting components.

    Does not call cross-edge counting or the optimized MaxD objective.
    """
    survivors=[i for i in range(n) if i not in removed]
    active=[(u,v) for u,v in edges if u not in removed and v not in removed]
    for count in range(len(active)+1):
        for deleted in combinations(range(len(active)),count):
            g={i:[] for i in survivors}
            for j,(u,v) in enumerate(active):
                if j not in deleted:
                    g[u].append(v);g[v].append(u)
            visited=set();valid=True
            for source in survivors:
                if source in visited:
                    continue
                stack=[source];communities=set()
                while stack:
                    v=stack.pop()
                    if v in visited:
                        continue
                    visited.add(v);communities.add(partition[v]);stack.extend(g[v])
                if len(communities)>1:
                    valid=False;break
            if valid:
                return count
    raise AssertionError('No cut found')


def main():
    start=time.perf_counter();rng=np.random.default_rng(20261203)
    comparisons=[];fixtures=[]
    for number in range(24):
        n=3+number%6;l=2+number%4
        edges=[(i,j) for i in range(n) for j in range(i+1,n) if rng.random()<(.15+.15*(number%4))]
        a=adjacency(n,edges)
        membership=np.zeros((n,l),dtype=bool)
        membership[np.arange(n),np.arange(n)%l]=True
        # Overlap is essential: the production partition is disjoint, but the
        # source HIS equations must also pass overlapping-cover fixtures.
        if number%2:
            membership|=rng.random((n,l))<.35
        authority=rng.uniform(.05,.9,size=n)
        alpha=np.full(l,.3) if number%3 else np.linspace(.1,.35,l)
        importance=np.where(membership,authority[:,None],0.)
        reference_seconds=optimized_seconds=0.;max_error=0.
        for iteration in range(1,1001):
            t=time.perf_counter();truth=reference_step(a,importance,alpha);reference_seconds+=time.perf_counter()-t
            t=time.perf_counter();actual=optimized_step(a,importance,alpha);optimized_seconds+=time.perf_counter()-t
            error=float(np.max(np.abs(actual-truth)));max_error=max(max_error,error)
            assert np.allclose(actual,truth,rtol=2e-14,atol=2e-14),(number,iteration,error)
            delta=float(np.max(truth-importance));importance=truth
            if delta<=1e-12:
                break
        else:
            raise AssertionError('Oracle convergence failure')
        score=reference_score(importance)
        optimized_score=subset_terms(importance)[1]
        assert np.allclose(score,optimized_score,rtol=2e-14,atol=2e-14)
        result=solve(a,membership,authority,alpha=alpha,tolerance=1e-12)
        assert np.allclose(result[0],importance,rtol=1e-11,atol=1e-11)
        fixtures.append(dict(fixture=number,nodes=n,communities=l,edges=len(edges),overlapping=bool(np.any(membership.sum(axis=1)>1)),
                             iterations=iteration,max_step_error=max_error,final_score_error=float(np.max(np.abs(score-optimized_score))),
                             reference_seconds=reference_seconds,optimized_seconds=optimized_seconds))
    for number,edges in enumerate([[(0,1),(1,2),(2,3)],[(0,1),(1,2),(2,0)],
                                   [(0,1),(1,2),(2,3),(3,0),(1,3)],[(0,1),(1,2),(2,3),(3,4),(1,4)]]):
        n=max(max(e) for e in edges)+2
        partition=np.arange(n,dtype=np.int32)%(2+number%2)
        array=np.asarray(edges,dtype=np.int32)
        base=exhaustive_min_cut(n,edges,partition,set())
        for k in range(3):
            for removed in combinations(range(n),k):
                reference=exhaustive_min_cut(n,edges,partition,set(removed))
                before,after,objective=maxd_partition_objective(array,partition,removed)
                assert before==base and after==reference and objective==base-reference
                comparisons.append(dict(fixture=number,removed=','.join(map(str,removed)),reference_cut=reference,optimized_cut=after,objective=objective))
        _,greedy,_=maxd_greedy(array,partition,list(map(str,range(n))))
        selected=[]
        for row in greedy:
            old=maxd_partition_objective(array,partition,selected)[2]
            gains={i:maxd_partition_objective(array,partition,selected+[i])[2]-old for i in range(n) if i not in selected}
            assert row['marginal_cut_decrease']==max(gains.values())
            selected.append(row['entity_index'])
            assert row['cumulative_cut_decrease']==maxd_partition_objective(array,partition,selected)[2]
    pq.write_table(pa.Table.from_pylist(fixtures),ROOT/'HIS_ORACLE_FIXTURES.parquet',compression='zstd')
    pq.write_table(pa.Table.from_pylist(comparisons),ROOT/'MAXD_EDGE_CUT_ORACLE.parquet',compression='zstd')
    receipt=dict(status='PASS',his_graphs=len(fixtures),his_overlapping_graphs=sum(f['overlapping'] for f in fixtures),
                 his_step_comparisons=sum(f['iterations'] for f in fixtures),
                 max_his_step_error=max(f['max_step_error'] for f in fixtures),
                 max_his_final_score_error=max(f['final_score_error'] for f in fixtures),
                 maxd_graphs=4,maxd_edge_subset_oracle_comparisons=len(comparisons),maxd_cut_error=0,
                 elapsed_seconds=time.perf_counter()-start,seed=20261203,
                 independence='literal source subset/neighbor loops vs sorted-importance CSR maxima; exhaustive edge-deletion/component oracle vs cross-edge counting')
    (ROOT/'ORACLE_RECEIPT.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(receipt),flush=True)


if __name__=='__main__':
    main()
