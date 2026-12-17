"""Analytic roles, literal ordered triples, categorical membership expectation,
and exhaustive independent-edge graph ensemble (N=4) as independent oracles."""
from itertools import permutations,product
import json
from pathlib import Path
import time

import numpy as np
from scipy import sparse

from roles_core import ROLES,eligible_paths,hard_scores,overlap_path_weights,gf_expected,group_permutation_probabilities

ROOT=Path(__file__).resolve().parent


def literal_role(x,y,z):
    if x==y==z:return 0
    if x==y:return 1
    if y==z:return 2
    if x==z:return 3
    return 4


def literal(A,groups):
    n=len(A);raw=np.zeros((n,5));partial=np.zeros((n,5));triples=[]
    for a,b,c in permutations(range(n),3):
        if A[a,b] and A[b,c] and not A[a,c]:
            triples.append((a,b,c))
            if min(groups[a],groups[b],groups[c])<0:continue
            role=literal_role(groups[a],groups[b],groups[c])
            denominator=sum(bool(A[a,j] and A[j,c]) for j in range(n) if j!=a and j!=c)
            raw[b,role]+=1;partial[b,role]+=1./denominator
    return raw,partial,triples


def main():
    started=time.perf_counter();checks=0;edge_policy_checks=0;fractional_checks=0;max_error=0.
    for expected,groups in enumerate(([0,0,0],[0,0,1],[0,1,1],[0,1,0],[0,1,2])):
        A=np.zeros((3,3),dtype=np.int32);A[0,1]=A[1,2]=1
        paths,g,_=eligible_paths(sparse.csr_matrix(A));raw,partial,_=hard_scores(3,paths,g,np.array(groups))
        assert raw[1,expected]==1 and raw[1].sum()==1 and partial[1,expected]==1
    # Reverse endpoint edge is permitted; forward endpoint edge eliminates it.
    A=np.array([[0,1,0],[0,0,1],[1,0,0]],dtype=np.int32)
    paths,g,_=eligible_paths(sparse.csr_matrix(A));assert (paths==[0,1,2]).all(axis=1).any();edge_policy_checks+=1
    A[0,2]=1;paths,g,_=eligible_paths(sparse.csr_matrix(A));assert not (paths==[0,1,2]).all(axis=1).any();edge_policy_checks+=1
    arcs=list(permutations(range(3),2))
    for mask in range(1<<len(arcs)):
        A=np.zeros((3,3),dtype=np.int32)
        for e,(u,v) in enumerate(arcs):A[u,v]=(mask>>e)&1
        paths,g,_=eligible_paths(sparse.csr_matrix(A))
        for groups in product(range(3),repeat=3):
            truth,truth_partial,triples=literal(A,groups)
            raw,partial,_=hard_scores(3,paths,g,np.array(groups))
            assert set(map(tuple,paths))==set(triples)
            assert np.array_equal(raw,truth) and np.array_equal(partial,truth_partial)
            checks+=1
    # Competing mediators in different categories share an ordered pair by 1/2.
    A=np.zeros((4,4),dtype=np.int32);A[0,1]=A[1,3]=A[0,2]=A[2,3]=1
    paths,g,_=eligible_paths(sparse.csr_matrix(A));groups=np.array([0,0,-1,1])
    raw,partial,meta=hard_scores(4,paths,g,groups)
    assert partial[1,1]==.5 and meta['all_partial'][2]==.5 and not meta['complete'][2]
    rng=np.random.default_rng(20261203)
    for _ in range(32):
        B=rng.dirichlet(np.ones(3),size=4)
        weights,valid,_=overlap_path_weights(B,paths)
        for p,(a,b,c) in enumerate(paths):
            reference=np.zeros(5)
            for x,y,z in product(range(3),repeat=3):reference[literal_role(x,y,z)]+=B[a,x]*B[b,y]*B[c,z]
            error=float(np.max(np.abs(reference-weights[p])));max_error=max(max_error,error)
            assert np.allclose(weights[p],reference,rtol=2e-14,atol=2e-14)
            fractional_checks+=1
    # Exhaust ALL 4-node directed loopless graphs; ensemble mean is exact for
    # each specified independent-edge probability, not a Monte Carlo check.
    n=4;arcs=list(permutations(range(n),2));groups=np.array([0,0,1,2]);stored=[];edgecounts=[]
    for mask in range(1<<len(arcs)):
        A=np.zeros((n,n),dtype=np.int32)
        for e,(u,v) in enumerate(arcs):A[u,v]=(mask>>e)&1
        raw,partial,_=literal(A,groups);stored.append((raw,partial));edgecounts.append(int(A.sum()))
    raw_array=np.array([r[0] for r in stored]);partial_array=np.array([r[1] for r in stored]);edgecounts=np.array(edgecounts)
    expected_checks=[]
    for density in (.2,.5,.8):
        mass=density**edgecounts*(1-density)**(len(arcs)-edgecounts)
        assert np.isclose(mass.sum(),1)
        expected_raw=np.tensordot(mass,raw_array,axes=1);expected_partial=np.tensordot(mass,partial_array,axes=1)
        analytical_raw,analytical_partial,_=gf_expected(groups,density*n*(n-1))
        assert np.allclose(expected_raw,analytical_raw,atol=2e-14)
        assert np.allclose(expected_partial,analytical_partial,atol=2e-14)
        expected_checks.append(dict(density=density,raw_error=float(np.max(np.abs(expected_raw-analytical_raw))),
                                    partial_error=float(np.max(np.abs(expected_partial-analytical_partial)))))
    # Exact fixed-group-size permutation mean, distinct from edge randomization.
    permutations_all=list(permutations(groups))
    counted=np.zeros(5)
    for labels in permutations_all:counted[literal_role(*labels[:3])]+=1/len(permutations_all)
    assert np.allclose(counted,group_permutation_probabilities(groups),atol=1e-14)
    result=dict(status='PASS',analytic_role_fixtures=5,edge_exclusion_direction_checks=edge_policy_checks,
                categorical_directed_graph_group_cases=checks,competing_unknown_broker_denominator='PASS',
                overlap_membership_assignment_oracle_cases=fractional_checks,max_overlap_error=max_error,
                exact_Gf_edge_ensemble_graphs=4096,exact_expected_checks=expected_checks,
                exact_group_permutation_probability_check='PASS',elapsed_seconds=time.perf_counter()-started,
                scope='generic directed binary graph and mutually exclusive groups; OVERLAP26 row-stochastic membership separately')
    (ROOT/'ORACLE_RECEIPT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
