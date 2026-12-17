"""Native valued Burt (2015) reinforced structural holes.

Uses the source's ordered-dyad equation. Input is an undirected, positive,
weighted one-mode adjacency mapping. Alter contacts are observed in the full
network; the ego is not silently removed from their neighborhoods.
"""
from __future__ import annotations
from itertools import combinations
from math import isclose


def _validate(graph):
    nodes=set(graph)
    out={}
    for i,adj in graph.items():
        row={}
        for j,w in adj.items():
            if i==j:
                raise ValueError("self-loops are outside this formula input contract")
            w=float(w)
            if w<=0:
                raise ValueError("present tie weights must be positive")
            if j not in nodes or i not in graph[j]:
                raise ValueError("weighted adjacency must be symmetric")
            if not isclose(w,float(graph[j][i]),rel_tol=0,abs_tol=1e-12):
                raise ValueError("weighted adjacency must be symmetric")
            row[j]=w
        out[i]=row
    return out


def weighted_rsh_ego(graph, ego):
    """Return raw and eligible-dyad-normalized RSH for one ego."""
    g=_validate(graph)
    if ego not in g:
        raise KeyError(ego)
    alters=list(g[ego])
    raw=0.0
    dyad_values={}
    for a,b in combinations(alters,2):
        ordered=[]
        for source,target in ((a,b),(b,a)):
            ties=g[source]
            strength=sum(ties.values())
            maximum=max(ties.values(),default=0.0)
            direct=ties.get(target,0.0)
            marginal=direct/maximum if maximum else 0.0
            proportional={k:w/strength for k,w in ties.items()} if strength else {}
            value=0.0
            for k,p_bk in proportional.items():
                if k in {target,source}:
                    continue
                kmax=max(g[k].values(),default=0.0)
                m_ka=g[k].get(target,0.0)/kmax if kmax else 0.0
                value+=(1.0-marginal)*p_bk*(1.0-m_ka)
            ordered.append(value)
        dyad_values[(a,b)]=(ordered[0]+ordered[1])/2.0
        raw+=dyad_values[(a,b)]
    denom=len(alters)*(len(alters)-1)/2
    return {"ego":ego,"degree":len(alters),"RSH_raw":raw,
            "RSH_normalized":raw/denom if denom else None,
            "eligible_dyads":int(denom),"dyad_scores":dyad_values,
            "weight_scale_invariant_by_formula":True}


def binary_rsh_reference(graph, ego):
    """Literal binary counterpart, useful as an independent parity oracle."""
    g={i:set(adj) for i,adj in graph.items()}
    if ego not in g:
        raise KeyError(ego)
    total=0.0
    for a,b in combinations(g[ego],2):
        for source,target in ((a,b),(b,a)):
            if target in g[source]:
                continue
            deg=len(g[source])
            if not deg:
                continue
            total+=0.5*sum((1.0/deg)*(1.0-(target in g[k]))
                           for k in g[source] if k not in {target,source})
    return total

