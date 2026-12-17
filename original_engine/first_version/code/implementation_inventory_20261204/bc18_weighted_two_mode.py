"""Native weighted Burchard-Cornwell two-mode formulas (2018, Eqs. 9-10).

Input weights are positive actor-to-affiliation incidence weights. Formula
cores retain the ego's affiliation boundary; weighted constraint is returned
as dyadic terms plus a clearly labeled derived sum, not as a source node-level
equation.
"""
from __future__ import annotations
from collections import defaultdict


def _validate(incidence):
    clean={}
    for actor,affiliations in incidence.items():
        clean[actor]={}
        for p,w in affiliations.items():
            w=float(w)
            if w<=0:
                raise ValueError("present incidence weights must be positive")
            clean[actor][p]=w
    return clean


def weighted_redundancy_pair(shared_same_class_contacts: int,
                             ego_same_class_contacts: int,
                             average_shared_tie_weight: float) -> float:
    """BC18 Eq. 9: |Gamma(i) intersect Gamma(j)|/(|Gamma(i)| * wt)."""
    if ego_same_class_contacts <= 0:
        raise ValueError("Gamma(i) must be nonempty")
    if average_shared_tie_weight <= 0:
        raise ValueError("wt must be positive")
    return shared_same_class_contacts / (ego_same_class_contacts * average_shared_tie_weight)


def weighted_constraint_pair(shared_affiliations: int,
                             ego_nonpendant_affiliations: int,
                             average_shared_tie_weight: float) -> float | None:
    """BC18 Eq. 10 dyadic c_ij; zero denominator is undefined."""
    if ego_nonpendant_affiliations <= 0:
        return None
    if average_shared_tie_weight <= 0:
        raise ValueError("wt must be positive")
    return (shared_affiliations / ego_nonpendant_affiliations) ** 2 * average_shared_tie_weight


def _average_tie_weight(incidence, ego, alter, shared):
    values=[incidence[ego][p] for p in shared]+[incidence[alter][p] for p in shared]
    if not values:
        return None
    return sum(values)/len(values)


def bc18_weighted_ego(incidence, ego):
    """Evaluate weighted native ES/redundancy and dyadic constraint for ego.

    Gamma(j) is built only from the ego's opposite-class affiliation boundary.
    Upsilon*_ego removes pendant opposite-class nodes using their full-network
    incidence degree. Weighted constraint aggregation is explicitly derived.
    """
    x=_validate(incidence)
    if ego not in x:
        raise KeyError(ego)
    ego_aff=set(x[ego])
    attached=defaultdict(set)
    opposite_degree=defaultdict(int)
    for actor,aff in x.items():
        for p in aff:
            attached[p].add(actor)
            opposite_degree[p]+=1
    alters=set().union(*(attached[p] for p in ego_aff))-({ego} if ego_aff else set())
    alters=sorted(alters,key=str)
    gamma_i=set(alters)
    nonpendant={p for p in ego_aff if opposite_degree[p]>1}

    redundancy={}; dyadic={}; means={}
    for j in alters:
        shared=ego_aff & set(x[j])
        # Every j is in the ego-conditioned same-class neighborhood.
        gamma_j=set()
        for p in shared:
            gamma_j.update(attached[p])
        gamma_j.discard(j)
        common_same=len(gamma_i & gamma_j)
        wt=_average_tie_weight(x,ego,j,shared)
        if wt is None:
            raise ArithmeticError("ego-conditioned alter has no shared affiliation")
        means[j]=wt
        redundancy[j]=weighted_redundancy_pair(common_same,len(gamma_i),wt)
        dyadic[j]=weighted_constraint_pair(len(shared),len(nonpendant),wt)

    es=float(len(gamma_i)-sum(redundancy.values()))
    defined=[v for v in dyadic.values() if v is not None]
    return {"ego":ego,"same_class_contacts":len(gamma_i),
            "weighted_redundancy_by_alter":redundancy,"shared_tie_mean_by_alter":means,
            "effective_size_native_weighted_derived":es,
            "nonpendant_opposite_contacts":len(nonpendant),
            "weighted_constraint_dyadic_by_alter":dyadic,
            "weighted_constraint_sum_derived":sum(defined) if defined else (0.0 if not alters else None),
            "weighted_constraint_sum_status":"DERIVED_SUM_OF_EQ10_DYADS",
            "ego_boundary_opposite_contacts":len(ego_aff)}

