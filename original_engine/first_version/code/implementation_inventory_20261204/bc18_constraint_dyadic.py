"""Burchard-Cornwell 2018 Eq. 7 native dyadic constraint.

The ego denominator is its number of eligible affiliations that include at
least one other actor. This returns the per-dyad values; summing them is a
separate aggregation and is not mislabeled as the native dyadic construct.
"""
from __future__ import annotations


def dyadic_constraint(actor_affiliations, affiliation_actors, ego):
    """Return ``{alter: c_ego,alter}`` for alters sharing an ego affiliation.

    Inputs are mappings from actor to affiliation IDs and from affiliation ID
    to actor IDs. The network is a two-mode incidence relation; no projection
    is constructed.
    """
    ego_affiliations = set(actor_affiliations.get(ego, ()))
    eligible = {
        affiliation
        for affiliation in ego_affiliations
        if set(affiliation_actors.get(affiliation, ())) - {ego}
    }
    alters = set().union(
        *(set(affiliation_actors.get(affiliation, ())) - {ego}
          for affiliation in eligible)
    ) if eligible else set()
    denominator = len(eligible)
    if denominator == 0:
        return {}
    return {
        alter: (len(eligible & set(actor_affiliations.get(alter, ()))) / denominator) ** 2
        for alter in sorted(alters)
    }
