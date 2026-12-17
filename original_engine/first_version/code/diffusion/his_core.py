"""Lou et al. (2013), Sec.3.1 Eq.2-4/Alg.1; source cardinality beta.

The reference explicitly enumerates S. The optimized kernel uses an exact
cardinality/suffix-max reduction, not a truncated community family.
"""
from itertools import combinations
import heapq
import time

import numpy as np
from scipy import stats


def beta_source(l):
    beta=.5-np.power(.5,np.arange(1,l+1,dtype=float))
    beta[0]=0. # size-one subsets are excluded by Definition 2.
    return beta


def subset_terms(importance):
    """max_{S containing i, |S|>=2} beta_|S| min_{j in S} I_j.

    Let sorted row values be s_1>=...>=s_l. At rank r, the optimum
    over q is max_{q>=max(r,2)} beta_q*s_q: for q<r the minimum is
    s_r and beta_q<=beta_r. A reverse cumulative maximum computes
    every i exactly. This requires the source nondecreasing beta_q.
    """
    n,l=importance.shape
    assert l>=2
    order=np.argsort(-importance,axis=1,kind='stable')
    ordered=np.take_along_axis(importance,order,axis=1)
    weighted=ordered*beta_source(l)[None,:]
    suffix=np.maximum.accumulate(weighted[:,::-1],axis=1)[:,::-1]
    terms=np.empty_like(importance)
    np.put_along_axis(terms,order,suffix,axis=1)
    return terms,weighted.max(axis=1),weighted.argmax(axis=1)+1


def optimized_step(a,importance,alpha):
    reinforcement,_,_=subset_terms(importance)
    broadcast=importance*alpha[None,:]+reinforcement
    received=np.zeros_like(importance)
    # Each column performs a CSR neighborhood maximum. Empty rows receive 0.
    nonempty=np.flatnonzero(np.diff(a.indptr)>0)
    if len(nonempty):
        starts=a.indptr[nonempty]
        for j in range(importance.shape[1]):
            values=broadcast[a.indices,j]
            received[nonempty,j]=np.maximum.reduceat(values,starts)
    return np.maximum(importance,received)


def reference_step(a,importance,alpha):
    n,l=importance.shape
    families=[s for size in range(2,l+1) for s in combinations(range(l),size)]
    result=importance.copy()
    for v in range(n):
        for u in a.indices[a.indptr[v]:a.indptr[v+1]]:
            for i in range(l):
                for subset in families:
                    if i in subset:
                        h=min(importance[u,j] for j in subset)
                        value=alpha[i]*importance[u,i]+(.5-.5**len(subset))*h
                        result[v,i]=max(result[v,i],value)
    return result


def reference_score(importance):
    n,l=importance.shape
    answer=np.zeros(n)
    for subset_size in range(2,l+1):
        for subset in combinations(range(l),subset_size):
            for v in range(n):
                answer[v]=max(answer[v],(.5-.5**subset_size)*min(importance[v,j] for j in subset))
    return answer


def solve(a,membership,authority,alpha=.3,tolerance=1e-12,max_iterations=10000,keep_states=False):
    n,l=membership.shape
    assert l>=2 and np.all(membership.sum(axis=1)>0)
    alpha=np.broadcast_to(np.asarray(alpha,dtype=float),(l,))
    gamma=float(np.max(alpha)+beta_source(l)[-1])
    assert np.all(alpha>=0) and gamma<1
    assert np.all((authority>=0)&(authority<=1))
    importance=np.where(membership,authority[:,None],0.)
    history=[];states=[importance.copy()] if keep_states else None
    start=time.perf_counter()
    for iteration in range(1,max_iterations+1):
        nxt=optimized_step(a,importance,alpha)
        delta=float(np.max(nxt-importance))
        assert np.min(nxt-importance)>=-1e-15 and np.max(nxt)<=1+1e-14
        history.append(dict(iteration=iteration,max_increment=delta,changed_entries=int(np.count_nonzero(nxt!=importance)),elapsed_seconds=time.perf_counter()-start))
        importance=nxt
        if keep_states:
            states.append(importance.copy())
        if delta<=tolerance:
            break
    else:
        raise RuntimeError(f'HIS did not converge within {max_iterations} iterations')
    _,score,best_size=subset_terms(importance)
    residual=float(np.max(optimized_step(a,importance,alpha)-importance))
    return importance,score,best_size,history,dict(iterations=iteration,last_increment=delta,
        fixed_point_residual=residual,gamma=gamma,tolerance=tolerance,solver_seconds=time.perf_counter()-start),states


def ranks(scores,labels):
    start=time.perf_counter()
    order=np.lexsort((np.asarray(labels),-scores))
    forced=np.empty(len(scores),dtype=np.int32)
    forced[order]=np.arange(1,len(scores)+1)
    average=stats.rankdata(-scores,method='average')
    return average,forced,time.perf_counter()-start


def maxd_partition_objective(edges,partition,removed=()):
    """Exact Eq.7 for disjoint exhaustive terminal communities, unit edges.

    Every cross-community edge must be cut; deleting all such edges suffices.
    Therefore MC equals the cross-edge count. Q is cross-edge coverage by VSH.
    This is not a claimed reproduction of MaxD-AL1 or MaxD-AL2.
    """
    cross=edges[partition[edges[:,0]]!=partition[edges[:,1]]]
    removed=np.asarray(list(removed),dtype=np.int32)
    surviving=~np.isin(cross[:,0],removed)&~np.isin(cross[:,1],removed)
    return len(cross),int(surviving.sum()),int((~surviving).sum())


def maxd_greedy(edges,partition,labels):
    """Analyst full-candidate greedy ordering of the exact restricted Eq.7."""
    start=time.perf_counter()
    n=len(partition)
    cross=edges[partition[edges[:,0]]!=partition[edges[:,1]]]
    neighbors=[[] for _ in range(n)]
    for u,v in cross:
        neighbors[u].append(int(v));neighbors[v].append(int(u))
    gain=np.array([len(x) for x in neighbors],dtype=np.int64)
    singleton=gain.copy()
    heap=[(-int(gain[i]),labels[i],i) for i in range(n)];heapq.heapify(heap)
    selected=np.zeros(n,dtype=bool)
    rows=[];cumulative=0
    while heap:
        negative,_,v=heapq.heappop(heap)
        if selected[v] or -negative!=gain[v]:
            continue
        marginal=int(gain[v]);cumulative+=marginal;selected[v]=True
        rows.append(dict(entity_index=v,forced_greedy_position=len(rows)+1,marginal_cut_decrease=marginal,
                         cumulative_cut_decrease=cumulative,remaining_cut=len(cross)-cumulative,
                         forced_zero_gain=marginal==0))
        for u in neighbors[v]:
            if not selected[u]:
                gain[u]-=1
                heapq.heappush(heap,(-int(gain[u]),labels[u],u))
    assert len(rows)==n and cumulative==len(cross)
    return singleton,rows,dict(base_min_cut=len(cross),greedy_seconds=time.perf_counter()-start,
                              algorithm='ANALYST_FULL_CANDIDATE_GREEDY_OF_SOURCE_EQ7_RESTRICTED_CASE',
                              source_AL1_AL2_reproduction=False)
