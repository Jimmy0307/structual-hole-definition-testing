"""Shared fixtures for the P4 lane pathfam tests (not a test module).

Plugins / helpers are imported from S\\methods (or from PATHFAM_METHODS_DIR during staging); the harness interface is
validated through harness/shb_plugin.load_plugin.  Graph dicts use the harness one-mode shape of _p4_c1b_testutil.
"""
from __future__ import annotations

import importlib
import itertools
import os
import sys
from pathlib import Path

S = Path(__file__).resolve().parents[1]
METHODS = Path(os.environ.get("PATHFAM_METHODS_DIR") or (S / "methods")).resolve()
for _p in (METHODS, S / "methods", S / "harness", S / "tests"):
    if str(_p) not in sys.path:
        sys.path.insert(0 if _p == METHODS else len(sys.path), str(_p))
sys.dont_write_bytecode = True

import _p4_c1b_testutil as T  # noqa: E402

one_mode_graph = T.one_mode_graph
random_adj = T.random_adj
sidecar_one_mode = T.sidecar_one_mode


def mod(name: str):
    return importlib.import_module(name)


def all_graphs(n: int):
    """Every labelled simple graph on n nodes as {node: set(neighbours)}."""
    pairs = list(itertools.combinations(range(n), 2))
    for mask in range(1 << len(pairs)):
        adj = {v: set() for v in range(n)}
        for bit, (a, b) in enumerate(pairs):
            if mask >> bit & 1:
                adj[a].add(b)
                adj[b].add(a)
        yield adj


def dense(adj: dict):
    import numpy as np

    n = len(adj)
    M = np.zeros((n, n))
    for a in adj:
        for b in adj[a]:
            M[a, b] = 1.0
    return M


def from_edges(n: int, edges) -> dict:
    adj = {v: set() for v in range(n)}
    for a, b in edges:
        adj[a].add(b)
        adj[b].add(a)
    return adj


def rows_all(plugin, graph: dict) -> list[dict]:
    return plugin.compute_chunk(graph, list(range(graph["node_count"])), plugin.PARAMETERS)


def load_via_harness(method: str):
    import shb_plugin as plug

    return plug.load_plugin(METHODS / f"{method}.py", METHODS)
