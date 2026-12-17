import math
from itertools import combinations
import networkx as nx
import pytest
from metrics_v2 import score,native_closure_reference

@pytest.mark.parametrize('G',[nx.empty_graph(5),nx.path_graph(2),nx.star_graph(5),nx.complete_graph(5),nx.path_graph(3),nx.cycle_graph(3),nx.cycle_graph(4),nx.barbell_graph(4,1),nx.disjoint_union(nx.path_graph(3),nx.complete_graph(4)),nx.complete_bipartite_graph(2,4),nx.wheel_graph(8)])
def test_independent_reference_all_nodes(G):
    g={i:set(G[i]) for i in G}
    for i in G:
        s=score(g,i);C=nx.constraint(G,nodes=[i])[i];ES=nx.effective_size(G,nodes=[i])[i]
        if not G.degree(i):
            assert s['constraint'] is None and math.isnan(C);continue
        assert s['constraint']==pytest.approx(C)
        assert s['effective_size']==pytest.approx(ES)
        assert sum(s[f'js{j}'] for j in range(1,8))==pytest.approx(C)
        E=G.subgraph({i,*G[i]})
        assert s['ego_betweenness']==pytest.approx(nx.betweenness_centrality(E,normalized=False)[i])
        assert s['effective_size']==pytest.approx(1+2*s['P']/s['degree'])

def test_external_substitute_same_volume_lower_exclusivity():
    G=nx.star_graph(4);before=score({i:set(G[i]) for i in G},0)
    G.add_edges_from([(1,5),(2,5)]);after=score({i:set(G[i]) for i in G},0)
    assert before['P']==after['P'] and after['PQ']<before['PQ']
    assert before['ego_betweenness']==after['ego_betweenness']

def test_true_simple_bipartite_paths():
    six=[('a','x'),('b','x'),('b','y'),('c','y'),('c','z'),('a','z')]
    assert native_closure_reference(six)['closure']==1
    assert native_closure_reference([('a','x'),('a','y'),('b','x'),('b','y')])['four_paths']==0

def test_knowledge_attributes_do_not_change_topology_scores():
    G=nx.path_graph(3);g={i:set(G[i]) for i in G};a=score(g,1)
    nx.set_node_attributes(G,{0:'same',2:'same'},'knowledge')
    assert a==score(g,1)
    # Therefore these topological scores cannot directly measure knowledge similarity.

def test_shadow_ego_published_sequence():
    G=nx.star_graph(8);out=[]
    for competitors in range(9):
        g={i:set(G[i]) for i in G};s=score(g,0);out.append(s)
        if competitors<8:
            v=competitors+1
            G.add_edges_from((v,u) for u in range(1,9) if u!=v)
    assert out[0]['constraint']==pytest.approx(.125)
    # Independent analytic sum: shadow alter receives seven 1/(8*2)
    # indirect contributions; each ordinary alter receives 1/(8*8).
    expected=(1/8+7/(8*2))**2+7*(1/8+1/(8*8))**2
    assert out[1]['constraint']==pytest.approx(expected)
    assert out[1]['P']==21
    assert out[1]['PQ']==pytest.approx(10.5)
    assert out[2]['constraint']<out[1]['constraint']
    assert out[2]['PQ']<out[1]['PQ']
