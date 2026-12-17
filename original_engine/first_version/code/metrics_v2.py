"""Sparse exact binary undirected measures. Restricted to O_j=1.

JS term names follow the baseline registry, with exact ordered cross-products.
Source fidelity and algebraic parity are recorded as separate gates.
"""
from itertools import combinations
from math import comb, log

def score(g, i):
    alters = g[i]
    k = len(alters)
    base = dict(degree=k, P=0, PQ=0., PQ_exclusive=0, Q=None,ego_betweenness=0.,
                constraint=None, effective_size=None, efficiency=None,
                closure=None, hierarchy=None, redundancy=None,
                js1=None, js2=None, js3=None, js4=None, js5=None, js6=None, js7=None)
    if not k:
        return base
    t = sum(len(g[j] & alters) for j in alters) // 2
    P = comb(k, 2) - t
    C = 0.; t4 = t5 = t6 = t7 = 0.; local=[]
    for j in alters:
        mids = g[j] & alters
        x = [1./(k*len(g[q])) for q in mids]
        indirect = sum(x)
        cj = (1./k + indirect)**2
        C += cj; local.append(cj)
        t4 += 2.*indirect/k
        diag = sum(a*a for a in x)
        t5 += diag
        quad = 0.
        for q in mids:
            for r in g[q] & mids:
                if q < r: quad += 2./(k*k*len(g[q])*len(g[r]))
        t7 += quad
        t6 += indirect*indirect-diag-quad
    pq = 0.; exclusive = 0;ego_bc=0.
    for a,b in combinations(sorted(alters), 2):
        if b not in g[a]:
            c = len(g[a] & g[b])
            pq += 1./c
            ego_bc += 1./(1+len(g[a]&g[b]&alters))
            exclusive += (c==1)
    es = k - 2.*t/k
    hierarchy = (sum((v/C)*log(k*v/C) for v in local)/log(k)) if k>1 and C else None
    base.update(P=P, PQ=pq, PQ_exclusive=exclusive, Q=pq/P if P else None,ego_betweenness=ego_bc,
                constraint=C, effective_size=es, efficiency=es/k,
                closure=t/comb(k,2) if k>1 else None,
                hierarchy=hierarchy, redundancy=k-es,
                js1=1./k, js2=0., js3=0., js4=t4, js5=t5, js6=t6, js7=t7)
    return base

def native_closure_reference(incidence):
    """Enumerate simple L-R-L-R-L paths; closure uses a third R.

    Unordered endpoints counted once. This convention gives the same ratio as
    counting both orientations. Four-paths have five DISTINCT nodes.
    """
    L={}; R={}
    for a,b in incidence:
        L.setdefault(a,set()).add(b); R.setdefault(b,set()).add(a)
    paths=closed=0
    for center, rights in L.items():
        for r,s in combinations(sorted(rights),2):
            for a in R[r]-{center}:
                for b in R[s]-{center,a}:
                    paths+=1
                    closed+=bool((L[a]&L[b])-{r,s})
    return dict(four_paths=paths, closed_four_paths=closed,
                closure=closed/paths if paths else None)
