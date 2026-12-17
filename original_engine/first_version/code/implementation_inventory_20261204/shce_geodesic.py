"""Bounded exact GH20 source-equation implementation for arbitrary dmax.

The core enumerates shortest paths exactly on a declared small graph, preserving
the source's displayed delta^(ell-1) exponents and equal fractional allocation
over geodesics. It is not a large-network solver or calibrated payoff model.
"""
from __future__ import annotations
import math
import networkx as nx
import numpy as np


def shce_geodesic_payoff(adjacency, benefit, delta, dmax, gamma, eta,
                         max_nodes=64, max_geodesic_paths=100000):
    """Return GH20 SHCE scores and S/H matrices under explicit parameters.

    Positive-total benefit is rescaled to sum to n, matching the source.
    Empty graphs are rejected because the source cost normalizer 1^T A 1 is 0.
    """
    a=np.asarray(adjacency,dtype=float)
    if a.ndim!=2 or a.shape[0]!=a.shape[1]:
        raise ValueError("adjacency must be square")
    n=a.shape[0]
    if n>max_nodes:
        raise RuntimeError(f"bounded exact oracle supports at most {max_nodes} nodes")
    if not np.all(np.isfinite(a)) or not np.all((a==0)|(a==1)):
        raise ValueError("source implementation requires finite binary adjacency")
    if np.any(np.diag(a)!=0) or not np.array_equal(a,a.T):
        raise ValueError("source input must be undirected and loopless")
    if not math.isfinite(delta) or delta<0:
        raise ValueError("delta must be finite and nonnegative")
    if not isinstance(dmax,int) or dmax<1:
        raise ValueError("dmax must be a positive integer")
    if not (0<=gamma<=1 and 0<=eta<=1):
        raise ValueError("gamma and eta must lie in [0,1]")
    b=np.asarray(benefit,dtype=float)
    if b.shape!=(n,) or not np.all(np.isfinite(b)) or np.any(b<0):
        raise ValueError("benefit must be a finite nonnegative length-n vector")
    if b.sum()>0:
        b=b*(n/b.sum())
    edges=float(a.sum())
    if edges<=0:
        raise ValueError("empty graph has undefined source cost normalizer")

    graph=nx.from_numpy_array(a)
    S=np.zeros((n,n),dtype=float)
    H=np.zeros((n,n),dtype=float)
    geodesic_paths_seen=0
    for source in range(n):
        distances=nx.single_source_shortest_path_length(graph,source,cutoff=dmax)
        for target,distance in distances.items():
            if target==source or distance<2:
                continue
            paths=list(nx.all_shortest_paths(graph,source,target))
            geodesic_paths_seen+=len(paths)
            if geodesic_paths_seen>max_geodesic_paths:
                raise RuntimeError("shortest-path enumeration exceeded max_geodesic_paths")
            value=delta**(distance-1)
            S[source,target]+=value
            fraction=1.0/len(paths)
            intermediary_scale=value/(distance-1)
            for path in paths:
                for node in path[1:-1]:
                    H[node,target]+=intermediary_scale*fraction

    degree=a.sum(axis=1)
    cost_factor=float(np.ones(n) @ ((a+S) @ b) / edges)
    scores=(a+gamma*S+(1-gamma)*H)@b-eta*cost_factor*degree
    return {"scores":scores,"S":S,"H":H,"benefit_normalized":b,
            "parameters":{"delta":float(delta),"dmax":dmax,"gamma":float(gamma),"eta":float(eta)},
            "cost_factor":cost_factor,"source_adjacency_sum":edges,
            "ordered_shortest_paths_evaluated":geodesic_paths_seen,
            "formula_version":"GH20 displayed derivation delta^(ell-1); Table 1 prose discrepancy retained"}


