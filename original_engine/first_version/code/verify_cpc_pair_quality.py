"""Independent saved-output checks and global integer path-count identity."""
import json,time
from itertools import combinations
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import sparse
BASE=Path(__file__).parent;OUT=BASE/'cpc_pair_quality'

def main():
    start=time.time();A=sparse.load_npz(BASE/'cpc/group/projection_binary_csr.npz').astype(np.int32).tocsr();A.sort_indices()
    n=A.shape[0];quality=pd.read_parquet(OUT/'CPC_GROUP_P_Q_PQ.parquet');core=pd.read_parquet(BASE/'cpc/group/NODE_LEVEL_BINARY_CORE.parquet')
    assert np.array_equal(quality.entity_index.to_numpy(),np.arange(n))
    assert np.array_equal(quality.entity_id.to_numpy(),core.entity_id.to_numpy())
    assert np.array_equal(quality.P.to_numpy(),core.P.to_numpy())
    assert quality.loc[quality.P==0,'Q'].isna().all()
    assert quality.loc[quality.P>0,'Q'].between(0,1).all()
    assert np.allclose(quality.PQ,quality.P*quality.Q.fillna(0),rtol=1e-12,atol=1e-7)
    total=singly=0
    # Integer support counts need no reciprocity weights or brokerage distribution.
    for a in range(0,n,128):
        rows=np.arange(a,min(a+128,n));Ar=A[rows];C=(Ar@A).tocsr();C=C-C.multiply(Ar)
        ridx=np.repeat(np.arange(len(rows)),np.diff(C.indptr));C.data[C.indices==rows[ridx]]=0;C.eliminate_zeros()
        total+=C.nnz;singly+=int((C.data==1).sum())
    assert total%2==0 and singly%2==0
    residual=float(quality.PQ.sum()-total/2)
    assert abs(residual)<1e-4
    assert int(quality.PQ_exclusive.sum())==singly//2
    degrees=np.diff(A.indptr);targets=[]
    for low,high in [(2,5),(6,20),(21,60),(61,120),(121,200)]:
        candidates=np.flatnonzero((degrees>=low)&(degrees<=high))
        targets.extend(candidates[::max(1,len(candidates)//6)][:6].tolist())
    maxerr=0.
    for i in targets:
        N=A.indices[A.indptr[i]:A.indptr[i+1]];p=0;pq=0.;ex=0
        neighbors={int(j):set(A.indices[A.indptr[j]:A.indptr[j+1]]) for j in N}
        for j,k in combinations(N,2):
            if k in neighbors[int(j)]:continue
            c=len(neighbors[int(j)]&neighbors[int(k)]);p+=1;pq+=1/c;ex+=(c==1)
        assert p==quality.P.iloc[i] and ex==quality.PQ_exclusive.iloc[i]
        maxerr=max(maxerr,abs(pq-quality.PQ.iloc[i]));assert abs(pq-quality.PQ.iloc[i])<1e-7
    receipt=dict(status='PASS_SAVED_ALL_NODE_IDENTITIES_PLUS_BOUNDED_INDEPENDENT_EGOS',nodes=n,
                 global_unordered_distance2_pairs=total//2,sum_node_PQ=float(quality.PQ.sum()),global_PQ_sum_error=residual,
                 global_sole_broker_pairs=singly//2,independent_exact_egos=len(targets),independent_ego_degree_range=[2,200],
                 max_independent_ego_PQ_error=maxerr,elapsed_seconds=time.time()-start,
                 caveat='Global identities check all nodes. Independent per-ego pair enumeration is bounded to stated degree strata; does not independently recompute every hub.')
    (OUT/'SAVED_RESULT_VALIDATION.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
if __name__=='__main__':main()
