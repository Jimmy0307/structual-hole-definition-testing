import numpy as np
import networkx as nx
from scipy import sparse
from metrics_v2 import score
from cpc_quality_profile_v2 import gathered

def test_masked_sparse_gather_matches_independent_pair_enumeration():
    for seed in range(30):
        G=nx.gnp_random_graph(8,.1+.02*seed,seed=seed)
        A=sparse.csr_matrix(nx.to_scipy_sparse_array(G,nodelist=list(range(8)),dtype=np.int32))
        pq=np.zeros(8);ex=np.zeros(8)
        for start in range(0,8,3):
            x,y=gathered(A,np.arange(start,min(start+3,8)));pq+=x;ex+=y
        g={i:set(G[i]) for i in G}
        for i in range(8):
            expected=score(g,i)
            assert abs(pq[i]-expected['PQ'])<1e-10
            assert ex[i]==expected['PQ_exclusive']
