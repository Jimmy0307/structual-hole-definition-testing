"""Test fixtures for the articulation/bridges and co-occurrence plugins (graph dicts in the P0 loader shape)."""
from __future__ import annotations

import importlib
import json
import random
import sys
from itertools import combinations
from pathlib import Path

S = Path(__file__).resolve().parents[1]
P0_SRC = S.parent / "p0_execution_unlock_20261207" / "src"
for p in (str(S / "methods"), str(P0_SRC)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sparse_local_constraint import build_sparse_adjacency  # noqa: E402  (P0 frozen helper, imported not copied)


def plugin(method_id: str):
    return importlib.import_module(method_id)


def make_graph(node_ids, edges) -> dict:
    node_ids = tuple(node_ids)
    edge_pairs = tuple(edges)
    adjacency, degree = build_sparse_adjacency(node_ids, edge_pairs)
    return {
        "node_ids": node_ids, "adjacency": adjacency, "degree": degree, "edge_pairs": edge_pairs,
        "node_count": len(node_ids), "edge_count": len(edge_pairs),
        "isolate_count": sum(d == 0 for d in degree), "max_degree": max(degree, default=0), "core_constraint": {},
    }


def cooc_graph(patents, population_n, extra_nodes=()) -> dict:
    """Graph + attached inputs from a literal incidence list (each patent = set of entity ids)."""
    import _bridge_cooc_common as C

    entities = sorted({e for p in patents for e in p} | set(extra_nodes))
    pos = {e: i for i, e in enumerate(entities)}
    membership = [0] * len(entities)
    pairs: dict = {}
    for p in patents:
        for e in set(p):
            membership[pos[e]] += 1
        for a, b in combinations(sorted(set(p)), 2):
            pairs[(pos[a], pos[b])] = pairs.get((pos[a], pos[b]), 0) + 1
    edges = [(entities[i], entities[j]) for (i, j) in sorted(pairs)]
    g = make_graph(entities, edges)
    inputs = {"window_id": "synthetic", "population_n": population_n, "membership": tuple(membership),
              "pair_count": dict(pairs), "incidence_sets": tuple(tuple(sorted(set(p))) for p in patents),
              "population_source": None}
    return C.attach_cooccurrence_inputs(g, inputs)


def random_patents(rng: random.Random):
    n = rng.randint(2, 14)
    ents = [f"e{k:02d}" for k in range(n)]
    patents = []
    for _ in range(rng.randint(1, 25)):
        size = rng.choice([1, 1, 2, 2, 3, 4])
        patents.append(set(rng.sample(ents, min(size, n))))
    return patents, len(patents) + rng.randint(0, 20)


def random_graph(rng: random.Random) -> dict:
    n = rng.randint(1, 18)
    nodes = [f"v{k:02d}" for k in range(n)]
    p = rng.choice([0.05, 0.1, 0.2, 0.35, 0.6])
    edges = [(a, b) for a, b in combinations(nodes, 2) if rng.random() < p]
    rng.shuffle(edges)
    return make_graph(nodes, edges)


def serialize(rows) -> str:
    return json.dumps(rows, sort_keys=True, separators=(",", ":"))
