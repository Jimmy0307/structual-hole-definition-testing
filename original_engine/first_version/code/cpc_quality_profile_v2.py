"""Avoid computing R*A at output positions masked away by A.

For endpoint a evaluate (A[neighbors(a),:] @ R[a,:].T) only.
The shared dense workspace is N x 2, never N x N.
"""
import json,time
from pathlib import Path
import numpy as np
from scipy import sparse

def gathered(A,rows):
    Ar=A[rows];C=(Ar@A).tocsr();C=C-C.multiply(Ar)
    ridx=np.repeat(np.arange(len(rows)),np.diff(C.indptr))
    C.data[C.indices==np.asarray(rows)[ridx]]=0;C.eliminate_zeros()
    n=A.shape[0];workspace=np.zeros((n,2));pq=np.zeros(n);ex=np.zeros(n)
    for pos,a in enumerate(rows):
        ids=C.indices[C.indptr[pos]:C.indptr[pos+1]];values=C.data[C.indptr[pos]:C.indptr[pos+1]]
        if not len(ids):continue
        workspace[ids,0]=1/values;workspace[ids,1]=(values==1)
        neighbors=A.indices[A.indptr[a]:A.indptr[a+1]]
        shares=A[neighbors]@workspace
        pq[neighbors]+=shares[:,0]/2;ex[neighbors]+=shares[:,1]/2
        workspace[ids]=0
    return pq,ex

def main():
    from cpc_pair_quality import contribution
    base=Path(__file__).parent;A=sparse.load_npz(base/'cpc/group/projection_binary_csr.npz').astype(np.int32).tocsr()
    rows=np.argsort(-np.diff(A.indptr))[:16]
    t=time.time();a,b=contribution(A,rows);old=time.time()-t
    t=time.time();c,d=gathered(A,rows);new=time.time()-t
    err=float(abs(a-c).max());exerr=float(abs(b-d).max())
    assert np.allclose(a,c,rtol=1e-12,atol=1e-9) and exerr<1e-9
    r=dict(status='PROFILE_PARITY_PASS',old_seconds=old,gather_seconds=new,max_abs_error=err,exclusive_error=exerr,rows=16)
    (base/'cpc_pair_quality'/'GATHER_PROFILE_RECEIPT.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
if __name__=='__main__':main()
