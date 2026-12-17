"""Test support for the Burt / EB20 plugins (not a test module)."""
from __future__ import annotations

import importlib
import json
import random
import sys
from pathlib import Path

S = Path(__file__).resolve().parents[1]
METHODS = S / "methods"
P0_SRC = S.parent / "p0_execution_unlock_20261207" / "src"
for _p in (str(METHODS), str(P0_SRC)):
    if _p not in sys.path:
        sys.path.append(_p)
sys.dont_write_bytecode = True

from sparse_local_constraint import build_sparse_adjacency  # noqa: E402  (P0, imported read-only)

TOYS = {
    "star3": (4, [(0, 1), (0, 2), (0, 3)]),
    "triangle": (3, [(0, 1), (0, 2), (1, 2)]),
    "path3": (3, [(0, 1), (1, 2)]),
    "tri_edge_isolate": (6, [(0, 1), (0, 2), (1, 2), (3, 4)]),
    "k4": (4, [(a, b) for a in range(4) for b in range(a + 1, 4)]),
}


def load_plugin(name: str):
    return importlib.import_module(name)


def make_graph(n: int, edges) -> dict:
    ids = tuple(f"n{i:03d}" for i in range(n))
    pairs = tuple((ids[a], ids[b]) for a, b in edges)
    adjacency, degree = build_sparse_adjacency(ids, pairs)
    return {
        "node_ids": ids, "adjacency": adjacency, "degree": degree, "edge_pairs": pairs,
        "node_count": n, "edge_count": len(pairs), "isolate_count": sum(d == 0 for d in degree),
        "max_degree": max(degree, default=0), "core_constraint": {},
    }


def toy(name: str) -> dict:
    return make_graph(*TOYS[name])


def random_graphs(count: int = 60, seed: int = 20261208):
    rng = random.Random(seed)
    for _ in range(count):
        n = rng.randint(1, 14)
        p = rng.choice((0.1, 0.25, 0.4, 0.7, 0.95))
        edges = [(a, b) for a in range(n) for b in range(a + 1, n) if rng.random() < p]
        yield make_graph(n, edges)


def run_all(plugin, graph: dict) -> list[dict]:
    return plugin.compute_chunk(graph, list(range(graph["node_count"])), plugin.PARAMETERS)


def serialize(rows) -> str:
    return json.dumps(rows, sort_keys=True, allow_nan=False)


def dense(graph: dict):
    import numpy as np

    n = graph["node_count"]
    A = np.zeros((n, n), dtype=np.int8)
    for i, nbrs in enumerate(graph["adjacency"]):
        for j in nbrs:
            A[i, j] = 1
    return A


def asymmetric_graph() -> dict:
    g = toy("path3")
    g = dict(g)
    g["adjacency"] = ((1,), (2,), (1,))  # 0->1 without 1->0
    return g


def weighted_toy(kind: str, n: int, teams) -> dict:
    """Graph + synthetic weighted payload built from patent teams (tuples of node ids)."""
    import _burt_eb20_common as C
    from itertools import combinations

    ids = tuple(f"n{i:03d}" for i in range(n))
    pos = {v: i for i, v in enumerate(ids)}
    counts = {}
    for team in teams:
        for a, b in combinations(sorted({pos[m] for m in team}), 2):
            counts[(a, b)] = counts.get((a, b), 0) + 1
    g = make_graph(n, sorted(counts))
    synthetic = tuple(tuple(t) for t in teams)
    cp = C.counts_payload(g, {k: float(v) for k, v in counts.items()}, window_id="synthetic", files=[],
                          checks={}, synthetic_teams=synthetic)
    payload = cp if kind == "tie_counts" else C.fractional_payload(g, teams, cp, window_id="synthetic", files=[],
                                                                  synthetic_teams=synthetic)
    return C.attach_weights(g, payload)


def random_weighted(kind: str, count: int = 60, seed: int = 20261208):
    rng = random.Random(seed)
    for _ in range(count):
        n = rng.randint(1, 12)
        teams = []
        for _ in range(rng.randint(0, 3 * n)):
            size = rng.choice((1, 2, 2, 2, 3, 3, 4))
            teams.append(tuple(f"n{v:03d}" for v in rng.sample(range(n), min(size, n))))
        yield weighted_toy(kind, n, teams)
