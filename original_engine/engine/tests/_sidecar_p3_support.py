"""Synthetic sidecar networks for the P3 plugin tests (not a test module).

Writes tiny NODES/EDGES/ARCS parquet files plus a NETWORK_RECEIPT.json (contract V1 shape, outputs hash-bound) into
a tmp folder and loads them through a minimal loader stub that returns the same graph dict shape as the harness
sidecar loader (harness/shb_graph_sidecar.load_sidecar_graph).  The cohort block uses the real ALL_UTILITY
year_2016 fingerprint (N = 303049) so that the population cross-check runs against the frozen CSV.
"""
from __future__ import annotations

import hashlib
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

COHORT_CSV = S.parent / "production_cohort_window_fingerprints_20261207" / "COHORT_WINDOW_FINGERPRINTS_ALL_POPULATIONS.csv"
WINDOW = "year_2016"
POPULATION_2016 = 303049
SORTED_SHA_2016 = "1e1bc603c619ef08b29edeee73dfc5fd10b09b9ba905ad3ddb95da2001dc2dad"
COHORT_CSV_SHA256 = "5e3d8144830a449805fc684fb78cc0aac734e7795e85cba59f906219fa6b9f38"


def load_plugin(name: str):
    return importlib.import_module(name)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write_table(path: Path, columns: dict) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    pq.write_table(pa.table(columns), path)


def _output(path: Path, rows: int) -> dict:
    return {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size, "rows": rows,
            "canonical_content_sha256": "0" * 64}


def _receipt(folder: Path, layer: str, graph_type: str, outputs: list, counts: dict, fractional_rule) -> Path:
    receipt = {
        "schema": "shb-sidecar-network-receipt/1", "network_layer": layer, "window_id": WINDOW,
        "graph_type": graph_type, "status": "NETWORK_PASS_BUILT_SIDECAR",
        "semantic_contract": {"directed": graph_type == "one_mode_directed", "fractional_rule": fractional_rule,
                              "weights": ["shared_patent_count"]},
        "cohort": {"cohort_id": "ALL_UTILITY", "fingerprint_csv": str(COHORT_CSV),
                   "fingerprint_csv_sha256": COHORT_CSV_SHA256, "sorted_patent_id_sha256": SORTED_SHA_2016,
                   "patent_count": POPULATION_2016},
        "inputs": [], "outputs": outputs, "counts": counts,
        "qa": {"no_self_loops": True, "u_lt_v": True, "degree_matches_edges": True, "strength_matches_edges": True,
               "recount_check": {"method": "synthetic test fixture"}},
    }
    path = folder / "NETWORK_RECEIPT.json"
    path.write_text(json.dumps(receipt, indent=1, sort_keys=True), encoding="utf-8")
    return path


def _ids(n: int) -> tuple[str, ...]:
    return tuple(f"n{i:03d}" for i in range(n))


def write_undirected(folder: Path, n: int, edges, *, layer: str = "CPC_subclass_projection", counts=None,
                     membership=None, fractional=None, fractional_rule=None, seed: int = 7) -> dict:
    """Write a one-mode undirected sidecar; returns the loaded graph dict (loader stub)."""
    rng = random.Random(seed)
    folder.mkdir(parents=True, exist_ok=True)
    pairs = sorted({(min(a, b), max(a, b)) for a, b in edges if a != b})
    counts = list(counts) if counts is not None else [rng.randint(1, 5) for _ in pairs]
    degree = [0] * n
    strength = [0] * n
    top = [0] * n
    for (a, b), c in zip(pairs, counts):
        for x in (a, b):
            degree[x] += 1
            strength[x] += c
            top[x] = max(top[x], c)
    if membership is None:
        membership = [max(1, t) + rng.randint(0, 4) for t in top]
    ids = _ids(n)
    _write_table(folder / "NODES.parquet", {
        "node_index": list(range(n)), "node_id": list(ids), "membership_count": list(membership),
        "degree": degree, "strength_count": strength})
    edge_cols = {"u": [a for a, _ in pairs], "v": [b for _, b in pairs], "shared_patent_count": counts}
    if fractional is not None:
        edge_cols["fractional_weight"] = [float(x) for x in fractional]
    _write_table(folder / "EDGES.parquet", edge_cols)
    outputs = [_output(folder / "EDGES.parquet", len(pairs)), _output(folder / "NODES.parquet", n)]
    counts_block = {"node_count": n, "edge_count": len(pairs), "isolate_count": degree.count(0),
                    "max_degree": max(degree, default=0), "arc_count": None, "incidence_rows": None}
    _receipt(folder, layer, "one_mode_undirected", outputs, counts_block, fractional_rule)
    return load_stub(folder, layer)


def write_directed(folder: Path, n: int, arcs, *, layer: str = "citation_directed") -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    arcs = sorted({(a, b) for a, b in arcs if a != b})
    nbrs = [set() for _ in range(n)]
    for a, b in arcs:
        nbrs[a].add(b)
        nbrs[b].add(a)
    degree = [len(x) for x in nbrs]
    ids = _ids(n)
    _write_table(folder / "NODES.parquet", {
        "node_index": list(range(n)), "node_id": list(ids), "membership_count": [1] * n, "degree": degree,
        "strength_count": [0] * n})
    _write_table(folder / "ARCS.parquet", {"src": [a for a, _ in arcs], "dst": [b for _, b in arcs],
                                           "arc_count": [1] * len(arcs)})
    outputs = [_output(folder / "ARCS.parquet", len(arcs)), _output(folder / "NODES.parquet", n)]
    counts_block = {"node_count": n, "edge_count": None, "isolate_count": degree.count(0),
                    "max_degree": max(degree, default=0), "arc_count": len(arcs), "incidence_rows": None}
    _receipt(folder, layer, "one_mode_directed", outputs, counts_block, None)
    return load_stub(folder, layer)


def load_stub(folder: Path, layer: str) -> dict:
    """Minimal loader with the harness sidecar graph-dict shape (files re-read; receipt sha bound)."""
    import pyarrow.parquet as pq

    receipt_path = folder / "NETWORK_RECEIPT.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    nodes = pq.read_table(folder / "NODES.parquet")
    ids = tuple(nodes.column("node_id").to_pylist())
    n = len(ids)
    graph_type = receipt["graph_type"]
    if graph_type == "one_mode_undirected":
        edges = pq.read_table(folder / "EDGES.parquet")
        u, v = edges.column("u").to_pylist(), edges.column("v").to_pylist()
        nbrs = [[] for _ in range(n)]
        for a, b in zip(u, v):
            nbrs[a].append(b)
            nbrs[b].append(a)
        adjacency = tuple(tuple(sorted(x)) for x in nbrs)
        body = {"adjacency": adjacency, "edge_pairs": tuple((ids[a], ids[b]) for a, b in zip(u, v)),
                "degree": tuple(len(x) for x in adjacency), "edge_count": len(u)}
    else:
        arcs = pq.read_table(folder / "ARCS.parquet")
        src, dst = arcs.column("src").to_pylist(), arcs.column("dst").to_pylist()
        out_adj = [[] for _ in range(n)]
        in_adj = [[] for _ in range(n)]
        for a, b in zip(src, dst):
            out_adj[a].append(b)
            in_adj[b].append(a)
        out_t = tuple(tuple(sorted(x)) for x in out_adj)
        in_t = tuple(tuple(sorted(x)) for x in in_adj)
        body = {"out_adjacency": out_t, "in_adjacency": in_t,
                "arc_pairs": tuple((ids[a], ids[b]) for a, b in zip(src, dst)),
                "degree": tuple(len(set(o) | set(i)) for o, i in zip(out_t, in_t)), "edge_count": len(src)}
    degree = body["degree"]
    return {**body, "node_ids": ids, "node_count": n, "isolate_count": sum(1 for d in degree if d == 0),
            "max_degree": max(degree, default=0), "core_constraint": None, "network_layer": layer,
            "window_id": WINDOW, "graph_type": graph_type, "network_dir": str(folder),
            "network_receipt_sha256": sha256(receipt_path)}


def random_edges(n: int, p: float, rng: random.Random) -> list[tuple[int, int]]:
    return [(a, b) for a in range(n) for b in range(a + 1, n) if rng.random() < p]


def random_arcs(n: int, p: float, rng: random.Random) -> list[tuple[int, int]]:
    return [(a, b) for a in range(n) for b in range(n) if a != b and rng.random() < p]


def prepared(plugin, graph: dict) -> dict:
    """Run the optional harness hooks exactly as shb_plugin.plugin_graph does (attach, then prepare)."""
    for hook in ("attach_domain_inputs", "prepare_graph"):
        fn = getattr(plugin, hook, None)
        if fn is not None:
            graph = fn(graph, graph.get("window_id", WINDOW))
    return graph


def run_plugin(plugin, graph: dict) -> list[dict]:
    if getattr(plugin, "UNIT_LEVEL", "node") in ("pair", "edge_list"):
        return plugin.graph_level(graph, plugin.PARAMETERS)
    return plugin.compute_chunk(graph, list(range(graph["node_count"])), plugin.PARAMETERS)


def serialize(rows: list[dict]) -> str:
    return "\n".join(json.dumps(r, sort_keys=True, separators=(",", ":")) for r in rows)
