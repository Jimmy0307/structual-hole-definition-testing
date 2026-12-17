from itertools import combinations
from collections import defaultdict

import networkx as nx
import numpy as np
import pytest

from weighted_rsh import weighted_rsh_ego, binary_rsh_reference
from bc18_weighted_two_mode import bc18_weighted_ego
from shce_geodesic import shce_geodesic_payoff
from attribute_augmented_ties import attribute_augmented_adjacency


def test_weighted_rsh_reduces_to_existing_binary_formula():
    graphs=[nx.star_graph(4),nx.path_graph(5),nx.cycle_graph(5),
            nx.complete_graph(4),nx.barbell_graph(3,1)]
    for graph in graphs:
        binary={i:{j:1.0 for j in graph[i]} for i in graph}
        for ego in graph:
            expected=binary_rsh_reference(binary,ego)
            actual=weighted_rsh_ego(binary,ego)
            assert actual["RSH_raw"]==pytest.approx(expected,abs=1e-12)
            assert actual["RSH_normalized"]==pytest.approx(
                expected/(graph.degree(ego)*(graph.degree(ego)-1)/2)
            ) if graph.degree(ego)>1 else actual["RSH_normalized"] is None


def test_weighted_rsh_uses_source_normalized_proportions_and_marginals():
    graph={
        "e":{"a":1.0,"b":1.0},
        "a":{"e":1.0,"k":2.0},
        "b":{"e":1.0},
        "k":{"a":2.0},
    }
    score=weighted_rsh_ego(graph,"e")
    # Ordered b->a contributes (1-0)*(1)*(1-0)=1; reverse a->b
    # contributes zero because b is a's strongest tie. Ego aggregates half.
    assert score["RSH_raw"]==pytest.approx(1.0/3.0)
    scaled={i:{j:7*w for j,w in adj.items()} for i,adj in graph.items()}
    assert weighted_rsh_ego(scaled,"e")["RSH_raw"]==pytest.approx(score["RSH_raw"])


def test_bc18_weighted_uses_paper_example_and_ego_boundary():
    # For ego e and alter a: one common same-class contact over |Gamma(e)|=3,
    # wt=(1+2)/2=1.5, so Eq. 9 gives 1/(3*1.5)=2/9.
    incidence={
        "e":{"p":1.0,"q":1.0},
        "a":{"p":2.0,"r":1.0},
        "b":{"p":1.0,"q":1.0},
        "c":{"q":1.0},
        "d":{"r":1.0},
    }
    out=bc18_weighted_ego(incidence,"e")
    assert out["weighted_redundancy_by_alter"]["a"]==pytest.approx(2/9)
    assert out["weighted_constraint_dyadic_by_alter"]["a"]==pytest.approx(3/8)
    assert out["weighted_constraint_sum_status"]=="DERIVED_SUM_OF_EQ10_DYADS"
    # The external-only r affiliation of a is not imported into the ego's
    # local same-class contact set or common-affiliation calculation.
    assert out["same_class_contacts"]==3
    assert out["ego_boundary_opposite_contacts"]==2


def test_bc18_weighted_unit_weights_match_binary_native_reference():
    incidence={"e":{"p":1.0,"q":1.0},"a":{"p":1.0,"r":1.0},
               "b":{"p":1.0,"q":1.0},"c":{"q":1.0},"d":{"r":1.0}}
    out=bc18_weighted_ego(incidence,"e")
    L={a:set(v) for a,v in incidence.items()}
    R=defaultdict(set)
    for a,ps in L.items():
        for p in ps:R[p].add(a)
    N=set().union(*(R[p] for p in L["e"]))-{"e"}
    binary_red={}
    binary_constraint={}
    denom=sum(len(R[p])>1 for p in L["e"])
    for j in N:
        gj=set()
        for p in L["e"]:
            if j in R[p]:gj.update(R[p]-{j})
        binary_red[j]=len(N&gj)/len(N)
        binary_constraint[j]=(len(L["e"]&L[j])/denom)**2
    assert out["effective_size_native_weighted_derived"]==pytest.approx(
        len(N)-sum(binary_red.values()))
    assert out["weighted_redundancy_by_alter"]==pytest.approx(binary_red)
    assert out["weighted_constraint_dyadic_by_alter"]==pytest.approx(binary_constraint)


def test_shce_dmax_three_adds_longer_geodesic_terms_exactly():
    A=nx.to_numpy_array(nx.path_graph(4),dtype=float)
    result=shce_geodesic_payoff(A,np.ones(4),delta=.5,dmax=3,gamma=.5,eta=0)
    assert result["S"][0,2]==pytest.approx(.5)
    assert result["S"][0,3]==pytest.approx(.25)
    assert result["H"][1,3]==pytest.approx(.125)
    assert result["scores"]==pytest.approx([1.375,2.875,2.875,1.375])


def test_shce_dmax_two_matches_independent_existing_geodesic_oracle():
    from shce_two_step import independent_geodesic
    for graph in [nx.path_graph(4),nx.cycle_graph(5),nx.star_graph(4),nx.complete_graph(4)]:
        A=nx.to_numpy_array(graph,dtype=float)
        params=dict(delta=.5,gamma=.25,eta=.5)
        actual=shce_geodesic_payoff(A,np.ones(len(A)),dmax=2,**params)["scores"]
        expected=independent_geodesic({i:set(graph[i]) for i in graph},**params)
        assert actual==pytest.approx([expected[i] for i in range(len(A))],abs=1e-10)


def test_attribute_ties_add_membership_inner_product_and_keep_observed_edges():
    A=np.array([[0,1,0,0],[1,0,0,0],[0,0,0,0],[0,0,0,0]],dtype=float)
    B=np.array([[1,0],[1,0],[0,1],[.5,.5]],dtype=float)
    out=attribute_augmented_adjacency(A,B)
    X=out["adjacency"].toarray()
    assert out["added_tie_count"]==3
    assert X[0,1]==1
    assert X[0,3]==pytest.approx(.5)
    assert X[2,3]==pytest.approx(.5)
    assert X[0,2]==0
    assert X==pytest.approx(X.T)




def test_ham_line9_adapter_removes_low_norm_and_uses_explicit_estimator():
    from ham_kmeans_stage import cluster_after_removing_spanners

    class FixedEstimator:
        def fit_predict(self, values):
            return np.arange(len(values)) % 2

    F=np.array([[0.01,0.0],[1.0,0.0],[0.0,1.0],[2.0,0.0]])
    out=cluster_after_removing_spanners(F,top_k=1,n_clusters=2,estimator=FixedEstimator())
    assert out["spanner_indices"].tolist()==[0]
    assert out["retained_indices"].tolist()==[1,2,3]
    assert out["cluster_labels"].tolist()==[0,1,0]
    assert out["solver_configuration"]=="caller-supplied; source defaults not recovered"
