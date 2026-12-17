import pytest
import networkx as nx
from weighted_projection import score_weighted

def mapping(G):
    g={n:{} for n in G}
    for a,b,d in G.edges(data=True):g[a][b]=g[b][a]=d['weight']
    return g

def test_uniform_scale_and_relabel():
    G=nx.Graph();G.add_weighted_edges_from([(0,1,.01),(0,2,2.),(1,2,7.),(2,3,3.),(1,3,.5)])
    g=mapping(G)
    for node in g:
        r=score_weighted(g,node)
        scaled={i:{j:w*300 for j,w in adj.items()} for i,adj in g.items()}
        sr=score_weighted(scaled,node)
        for field in ['constraint','effective_size','efficiency','size_term','density_term','hierarchy_term']:
            assert r[field]==pytest.approx(sr[field])
        assert sr['strength']==pytest.approx(300*r['strength'])
        assert r['constraint']==pytest.approx(nx.constraint(G,nodes=[node],weight='weight')[node])
        assert r['effective_size']==pytest.approx(nx.effective_size(G,nodes=[node],weight='weight')[node])

def test_directed_reversal_invariant_only_for_declared_symmetrization():
    D=nx.DiGraph();D.add_weighted_edges_from([(0,1,3),(1,0,2),(0,2,1),(2,1,4),(1,2,2)])
    def sym(D):
        g={n:{} for n in D}
        for a,b,d in D.edges(data=True):
            g[a][b]=g[a].get(b,0.)+d['weight']
            g[b][a]=g[b].get(a,0.)+d['weight']
        return g
    g=sym(D);rev=sym(D.reverse())
    for n in D:
        r=score_weighted(g,n)
        assert r==score_weighted(rev,n)
        assert r['constraint']==pytest.approx(nx.constraint(D,nodes=[n],weight='weight')[n])
    # This tests the mutually weighted operational variant, not preserved
    # transaction-flow direction: citation directional measures remain distinct.
