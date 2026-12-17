"""Source-transcribed He16 IRLS core; dense operations limited to n<=32 oracle."""
import numpy as np
from scipy import sparse
from scipy.sparse.linalg import eigsh, splu, LinearOperator
from scipy.stats import rankdata

EPSILON=1e-4
def make_B(A):
    A=sparse.csr_matrix(A,dtype=float)
    degree=np.asarray(A.sum(axis=1)).ravel()
    if np.any(degree<=0):raise ValueError('D inverse undefined for an isolate')
    return (sparse.eye(A.shape[0],format='csr')-sparse.diags(1/degree)@A).tocsr()
def objectives(B,F):
    sq=np.sum((B@F)**2,axis=1)
    return float(np.sqrt(sq).sum()),float(np.sqrt(sq+EPSILON).sum())
def assemble(B,F):
    sq=np.sum((B@F)**2,axis=1)
    q=1/(2*np.sqrt(sq+EPSILON))
    R=(B.T@sparse.diags(q)@B).tocsc()
    R=((R+R.T)*0.5).tocsc()
    if R.nnz>2_000_000:raise RuntimeError('SPARSE_R_NNZ_BUDGET')
    return q,R
def update(B,F,m,seed=20261203):
    q,R=assemble(B,F)
    shift=-1e-6
    factor=splu(R-shift*sparse.eye(R.shape[0],format='csc'))
    fill=int(factor.L.nnz+factor.U.nnz)
    if fill>10_000_000:raise RuntimeError('SPARSE_LU_NNZ_BUDGET')
    op=LinearOperator(R.shape,matvec=factor.solve,dtype=float)
    n=R.shape[0]
    if m+1>=n:raise ValueError('Need n>m+1 for sparse boundary-gap audit')
    vals,vecs=eigsh(R,k=m+1,sigma=shift,which='LM',OPinv=op,v0=np.random.default_rng(seed).normal(size=n),tol=1e-9,maxiter=3000,ncv=min(n,max(40,4*(m+1)+1)))
    order=np.argsort(vals);vals=vals[order];vecs=vecs[:,order];new=vecs[:,:m]
    residual=R@new-new*vals[:m]
    fro=float(np.sqrt(np.square(R.data).sum()))
    diag={'R_nnz':int(R.nnz),'LU_nnz':fill,'R_frobenius':fro,'selected_eigenvalues':vals[:m].tolist(),'boundary_next_eigenvalue':float(vals[m]),'boundary_eigengap':float(vals[m]-vals[m-1]),'eigen_residual_frobenius':float(np.linalg.norm(residual)),'eigen_residual_relative':float(np.linalg.norm(residual)/max(1.,fro)),'orthogonality_error':float(np.linalg.norm(new.T@new-np.eye(m)))}
    return new,diag
def projector_distance(F,G):
    return float(np.sqrt(max(0.,2*F.shape[1]-2*np.square(F.T@G).sum())))
def row_scores(F):
    score=np.linalg.norm(F,axis=1)
    return score,rankdata(np.round(score,12),method='average')
