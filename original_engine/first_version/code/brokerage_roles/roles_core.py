"""Source-verified GF89 raw/partial roles and OVERLAP26 Eq.5 roles.

Ordered distinct a->b->c, A[a,c]=0. A[c,a] is NOT an exclusion.
GF partial broker competition (1/g_ac) is distinct from membership fractionality.
"""
import time

import numpy as np
from scipy import sparse

ROLES=('coordinator','representative','gatekeeper','consultant','liaison')


def eligible_paths(a):
    start=time.perf_counter();a=a.tocsr();incoming=a.tocsc();n=a.shape[0]
    assert a.shape==(n,n) and np.all(a.data==1) and not np.any(a.diagonal())
    out_degree=np.diff(a.indptr);in_degree=np.diff(incoming.indptr)
    active=np.flatnonzero((out_degree>0)&(in_degree>0))
    pieces=[];non_distinct=0;direct_excluded=0
    rows=np.repeat(np.arange(n,dtype=np.int64),out_degree)
    edge_keys=rows*n+a.indices
    edge_keys=np.sort(edge_keys)
    for broker in active:
        left=incoming.indices[incoming.indptr[broker]:incoming.indptr[broker+1]]
        right=a.indices[a.indptr[broker]:a.indptr[broker+1]]
        src=np.repeat(left,len(right));dst=np.tile(right,len(left))
        valid=src!=dst;non_distinct+=int((~valid).sum());src=src[valid];dst=dst[valid]
        keys=src.astype(np.int64)*n+dst
        positions=np.searchsorted(edge_keys,keys)
        closed=(positions<len(edge_keys))&(edge_keys[np.minimum(positions,max(0,len(edge_keys)-1))]==keys)
        direct_excluded+=int(closed.sum());src=src[~closed];dst=dst[~closed]
        if len(src):pieces.append(np.column_stack((src,np.full(len(src),broker,dtype=np.int32),dst)))
    paths=np.concatenate(pieces).astype(np.int32) if pieces else np.empty((0,3),dtype=np.int32)
    keys=paths[:,0].astype(np.int64)*n+paths[:,2]
    unique,inverse,counts=np.unique(keys,return_inverse=True,return_counts=True)
    denominators=counts[inverse].astype(np.int64)
    reverse_keys=paths[:,2].astype(np.int64)*n+paths[:,0]
    loc=np.searchsorted(edge_keys,reverse_keys)
    reverse_present=(loc<len(edge_keys))&(edge_keys[np.minimum(loc,max(0,len(edge_keys)-1))]==reverse_keys) if len(edge_keys) else np.zeros(len(paths),dtype=bool)
    receipt=dict(nodes=n,edges=a.nnz,brokers_with_two_step_candidates=len(active),eligible_paths=len(paths),
                 distinct_brokered_ordered_pairs=len(unique),non_distinct_endpoint_paths_excluded=non_distinct,
                 direct_a_to_c_paths_excluded=direct_excluded,eligible_paths_with_reverse_c_to_a=int(reverse_present.sum()),
                 seconds=time.perf_counter()-start,edge_policy='GF89: exclude a->c only; reverse c->a permitted')
    return paths,denominators,receipt


def path_role_ids(groups,paths):
    ga,gb,gc=(groups[paths[:,j]] for j in range(3))
    valid=(ga>=0)&(gb>=0)&(gc>=0)
    role=np.full(len(paths),-1,dtype=np.int8)
    role[valid&(ga==gb)&(gb==gc)]=0
    role[valid&(ga==gb)&(gb!=gc)]=1
    role[valid&(ga!=gb)&(gb==gc)]=2
    role[valid&(ga==gc)&(ga!=gb)]=3
    role[valid&(ga!=gb)&(gb!=gc)&(ga!=gc)]=4
    assert np.all(role[valid]>=0)
    return role,valid


def hard_scores(n,paths,denominators,groups):
    role,valid=path_role_ids(groups,paths)
    raw=np.zeros((n,5),dtype=np.int64);partial=np.zeros((n,5))
    for j in range(5):
        selected=role==j
        raw[:,j]=np.bincount(paths[selected,1],minlength=n)
        partial[:,j]=np.bincount(paths[selected,1],weights=1./denominators[selected],minlength=n)
    all_paths=np.bincount(paths[:,1],minlength=n)
    known_paths=np.bincount(paths[valid,1],minlength=n)
    all_partial=np.bincount(paths[:,1],weights=1./denominators,minlength=n)
    complete=(groups>=0)&(all_paths==known_paths)
    assert np.array_equal(raw.sum(axis=1),known_paths)
    assert np.allclose(partial.sum(axis=1),np.bincount(paths[valid,1],weights=1./denominators[valid],minlength=n))
    assert np.isclose(all_partial.sum(),len(np.unique(paths[:,0].astype(np.int64)*n+paths[:,2])))
    return raw,partial,dict(all_paths=all_paths,known_paths=known_paths,unclassified_paths=all_paths-known_paths,
                            all_partial=all_partial,complete=complete,category_valid=groups>=0)


def overlap_path_weights(B,paths):
    valid_rows=np.isclose(B.sum(axis=1),1.,rtol=0,atol=1e-13)
    valid=valid_rows[paths].all(axis=1)
    weights=np.zeros((len(paths),5))
    selected=paths[valid]
    x,y,z=(B[selected[:,j]] for j in range(3))
    weights[valid,0]=np.sum(x*y*z,axis=1)
    weights[valid,1]=np.sum(x*y*(1-z),axis=1)
    weights[valid,2]=np.sum(y*z*(1-x),axis=1)
    weights[valid,3]=np.sum(x*z*(1-y),axis=1)
    weights[valid,4]=1-weights[valid,:4].sum(axis=1)
    assert np.all(weights>=-2e-14) and np.all(weights<=1+2e-14)
    assert np.allclose(weights[valid].sum(axis=1),1.,atol=2e-14)
    return weights,valid,valid_rows


def overlap_scores(B,paths):
    weights,valid,valid_rows=overlap_path_weights(B,paths)
    n=len(B);scores=np.zeros((n,5))
    for j in range(5):scores[:,j]=np.bincount(paths[:,1],weights=weights[:,j],minlength=n)
    total=np.bincount(paths[:,1],minlength=n);known=np.bincount(paths[valid,1],minlength=n)
    assert np.allclose(scores.sum(axis=1),known,atol=1e-12)
    return scores,dict(category_valid=valid_rows,all_paths=total,known_paths=known,
                       unclassified_paths=total-known,complete=valid_rows&(total==known))


def gf_expected(groups,edge_count):
    """GF89 Tables 1/3, complete disjoint groups, independent directed-edge null.

    Returns per-node expectations, not z scores or degree-conditioned inference.
    """
    n=len(groups);assert n>=3 and np.all(groups>=0)
    counts=np.bincount(groups);size=counts[groups].astype(np.int64)
    density=edge_count/(n*(n-1))
    probability=density*density*(1-density)
    opportunities=np.empty((n,5),dtype=np.int64)
    opportunities[:,0]=(size-1)*(size-2)
    opportunities[:,1]=(size-1)*(n-size)
    opportunities[:,2]=opportunities[:,1]
    opportunities[:,3]=int(np.sum(counts*(counts-1)))-size*(size-1)
    opportunities[:,4]=(n-size)**2-(int(np.sum(counts*counts))-size*size)
    assert np.all(opportunities>=0)
    assert np.all(opportunities.sum(axis=1)==(n-1)*(n-2))
    raw=probability*opportunities
    d2=density*density
    factor=-np.expm1((n-2)*np.log1p(-d2))/(d2*(n-2)) if 0<density<1 else 1. if density==0 else 1./(n-2)
    partial=raw*factor
    meta=dict(null='GF89_INDEPENDENT_DIRECTED_EDGE_BERNOULLI',nodes=n,edges=edge_count,density=density,
              brokerage_probability=probability,partial_expectation_factor=factor,
              raw_total_per_actor=probability*(n-1)*(n-2),
              global_partial_total=float(n*(n-1)*(1-density)*(-np.expm1((n-2)*np.log1p(-d2)))) if density<1 else 0.,
              variance_z_scores='NOT_IMPLEMENTED; NO_NORMAL_OR_INDEPENDENT_TRIAD_INFERENCE')
    return raw,partial,meta


def group_permutation_probabilities(groups):
    """Analyst fixed-graph label permutation, not the source Bernoulli-edge null."""
    assert np.all(groups>=0);n=len(groups);counts=np.bincount(groups).astype(np.float64)
    denominator=float(n*(n-1)*(n-2))
    same=float(np.sum(counts*(counts-1)*(counts-2))/denominator)
    pair=float(np.sum(counts*(counts-1)*(n-counts))/denominator)
    answer=np.array([same,pair,pair,pair,1-same-3*pair])
    assert np.all(answer>=-1e-14) and np.isclose(answer.sum(),1)
    return answer
