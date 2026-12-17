"""Build a Network from a plain edge list, so tests run the same code as the study."""
from __future__ import annotations

import itertools

import numpy as np
import scipy.sparse as sp

from patent_holes.networks import Network

Edges = list[tuple[str, str]]


def network(edges: Edges, layer: str = "technology") -> Network:
    ids = np.array(sorted({x for e in edges for x in e}), dtype=object)
    place = {x: i for i, x in enumerate(ids)}
    m = np.zeros((len(ids), len(ids)))
    for a, b in edges:
        m[place[a], place[b]] = m[place[b], place[a]] = 1
    adj = sp.csr_matrix(m)
    return Network(layer, "toy", ids, np.ones(len(ids), int), adj, adj, adj)


def star(n: int) -> Edges:
    return [("ego", f"a{i}") for i in range(n)]


def complete(n: int) -> Edges:
    return star(n) + [(f"a{i}", f"a{j}") for i, j in itertools.combinations(range(n), 2)]


def shadow(n: int) -> Edges:
    """A partner tied to all the other contacts."""
    return star(n) + [("a0", f"a{i}") for i in range(1, n)]
