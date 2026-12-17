"""OVERLAP26 Eq. 6 membership-induced tie augmentation.

For originally absent alter pairs x,y, use beta_xy = B_x dot B_y. Existing
binary ties remain 1. The result is a weighted adjacency; it is not observed
relationship data. Apply a separately declared Burt formula afterward.
"""
from __future__ import annotations
import numpy as np
from scipy import sparse


def attribute_augmented_adjacency(adjacency, membership):
    a=sparse.csr_matrix(adjacency,dtype=float)
    b=sparse.csr_matrix(membership,dtype=float)
    if a.shape[0]!=a.shape[1] or b.shape[0]!=a.shape[0]:
        raise ValueError("membership rows must align with square adjacency")
    if np.any(a.data<0) or np.any(a.data>1) or np.any((a.data!=0)&(a.data!=1)):
        raise ValueError("source tie input is binary")
    if np.any(b.data<0) or not np.all(np.isfinite(b.data)):
        raise ValueError("membership weights must be finite and nonnegative")
    if np.any(a.diagonal()!=0):
        raise ValueError("self-loops are outside the source construction")
    asym=(a-a.T).tocsr(); asym.eliminate_zeros()
    if asym.nnz:
        raise ValueError("source tie input must be undirected")
    mass=np.asarray(b.sum(axis=1)).ravel()
    valid=mass>0
    if not np.allclose(mass[valid],1.0,rtol=0,atol=1e-12):
        raise ValueError("positive membership rows must sum to one")
    similarity=(b@b.T).tocoo()
    out=a.tolil(copy=True)
    added=0
    for i,j,value in zip(similarity.row,similarity.col,similarity.data):
        if i<j and value>0 and a[i,j]==0:
            out[i,j]=float(value)
            out[j,i]=float(value)
            added+=1
    result=out.tocsr()
    result.eliminate_zeros(); result.sort_indices()
    return {"adjacency":result,"added_tie_count":added,
            "added_ties_are_observed_edges":False,
            "membership_zero_rows":int((~valid).sum()),
            "formula":"beta_xy = sum_g B_xg * B_yg for originally unconnected alters"}

