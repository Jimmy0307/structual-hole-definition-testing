"""Shared fixtures for the P4 Lane C1b plugin tests (not a test module).

* plain graph dicts in the harness shapes (one-mode adjacency tuples; two-mode memberships) for exhaustive checks;
* receipt-backed synthetic sidecars loaded through the REAL harness loader (harness/shb_graph_sidecar) for
  domain_check / oracle tests;
* the Lane C1 independent oracle script (p4_lane_c/methods/scripts/oracle_p4_lane_c.py) imported read-only for its
  brute-force source formulas (pq_bruteforce, js7_bruteforce, bc18_bruteforce, all_graphs, incidences);
* the real year_2017 windows through the harness NetworkIndex (read-only).
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import itertools
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

S = Path(__file__).resolve().parents[1]
for _p in (S / "methods", S / "harness"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))
sys.dont_write_bytecode = True

ORACLE_SCRIPT = S / "p4_lane_c" / "methods" / "scripts" / "oracle_p4_lane_c.py"
ONE_MODE = ("P", "Q", "PQ", "JS_seven_binary_O1")
TWO_MODE = ("BC_effective_size_binary", "BC_redundancy_binary", "BC_constraint_dyadic")
WINDOW = "year_2016"
COHORT_SORTED_2016 = "1e1bc603c619ef08b29edeee73dfc5fd10b09b9ba905ad3ddb95da2001dc2dad"


def plugin(name: str):
    return importlib.import_module(name)


_ORACLE = {}


def lane_c1_oracle():
    """The Lane C1 oracle module (source-formula brute force); bytecode writing disabled."""
    if "m" not in _ORACLE:
        spec = importlib.util.spec_from_file_location("p4_lane_c1_oracle_script", ORACLE_SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _ORACLE["m"] = module
    return _ORACLE["m"]


# ------------------------------------------------------------------------------------------------ one-mode dicts

def one_mode_graph(adj: dict, layer: str = "CPC_subclass_projection") -> dict:
    """Harness-shaped one-mode graph dict from {node: set(neighbours)} with nodes 0..n-1 (no receipt)."""
    n = len(adj)
    ids = tuple(f"n{i:03d}" for i in range(n))
    adjacency = tuple(tuple(sorted(adj[i])) for i in range(n))
    pairs = tuple((ids[a], ids[b]) for a in range(n) for b in adjacency[a] if a < b)
    degree = tuple(len(a) for a in adjacency)
    return {"node_ids": ids, "adjacency": adjacency, "degree": degree, "edge_pairs": pairs, "node_count": n,
            "edge_count": len(pairs), "isolate_count": degree.count(0), "max_degree": max(degree, default=0),
            "core_constraint": None, "network_layer": layer, "window_id": WINDOW, "graph_type": "one_mode_undirected"}


def random_adj(n: int, p: float, rng: random.Random) -> dict:
    adj = {v: set() for v in range(n)}
    for a, b in itertools.combinations(range(n), 2):
        if rng.random() < p:
            adj[a].add(b)
            adj[b].add(a)
    return adj


def table1_graph(k: int) -> dict:
    """BCON26 Table 1 (PDF p. 30): ego 0 + 8 alters; k 'shadow brokers' tied to every other alter."""
    adj = {v: set() for v in range(9)}
    for a in range(1, 9):
        adj[0].add(a)
        adj[a].add(0)
    for s in range(1, 1 + k):
        for a in range(1, 9):
            if a != s:
                adj[s].add(a)
                adj[a].add(s)
    return adj


def rows_all(p, graph: dict) -> list[dict]:
    if getattr(p, "UNIT_LEVEL", "node") in ("pair", "edge_list"):
        return p.graph_level(graph, p.PARAMETERS)
    return p.compute_chunk(graph, list(range(graph["node_count"])), p.PARAMETERS)


def serialize(rows: list[dict]) -> str:
    return "\n".join(json.dumps(r, sort_keys=True, separators=(",", ":")) for r in rows)


# ------------------------------------------------------------------------------------------------ two-mode dicts

def two_mode_graph(Lmap: dict, layer: str = "assignee_patent_incidence") -> dict:
    """Harness-shaped two-mode graph from {actor: set(patent labels)}; actors renamed a000.. in sorted key order."""
    actors = sorted(Lmap)
    ids = tuple(f"a{i:03d}" for i in range(len(actors)))
    patent_ids = tuple(sorted({p for a in actors for p in Lmap[a]}))
    pos = {p: i for i, p in enumerate(patent_ids)}
    memberships = tuple(tuple(sorted(pos[p] for p in Lmap[a])) for a in actors)
    degree = tuple(len(m) for m in memberships)
    return {"node_ids": ids, "memberships": memberships, "patent_ids": patent_ids, "degree": degree,
            "node_count": len(ids), "edge_count": sum(degree), "isolate_count": degree.count(0),
            "max_degree": max(degree, default=0), "core_constraint": None, "network_layer": layer,
            "window_id": WINDOW, "graph_type": "two_mode"}


def index_maps(Lmap: dict) -> tuple[dict, dict, dict]:
    """(L by actor index, R by patent label, actor label -> index) for the brute-force oracle."""
    actors = sorted(Lmap)
    index = {a: i for i, a in enumerate(actors)}
    Li = {index[a]: set(Lmap[a]) for a in actors}
    Ri = defaultdict(set)
    for a in actors:
        for p in Lmap[a]:
            Ri[p].add(index[a])
    return Li, Ri, index


def random_incidence(rng: random.Random, na: int, ne: int, p: float) -> dict:
    L = {a: set() for a in range(na)}
    for a in range(na):
        for e in range(ne):
            if rng.random() < p:
                L[a].add(f"e{e}")
    return L


# ------------------------------------------------------------------------------------------------ sidecar fixtures

def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write(path: Path, columns: dict) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    pq.write_table(pa.table(columns), path)


def _record(path: Path, rows: int) -> dict:
    return {"path": str(path), "sha256": _sha(path), "bytes": path.stat().st_size, "rows": rows,
            "canonical_content_sha256": "0" * 64}


def _receipt(folder: Path, layer: str, graph_type: str, outputs: list, counts: dict) -> Path:
    receipt = {"schema": "shb-sidecar-network-receipt/1", "network_layer": layer, "window_id": WINDOW,
               "graph_type": graph_type, "status": "NETWORK_PASS_BUILT_SIDECAR",
               "semantic_contract": {"directed": False, "fractional_rule": None, "weights": []},
               "cohort": {"cohort_id": "ALL_UTILITY", "sorted_patent_id_sha256": COHORT_SORTED_2016,
                          "recomputed_sorted_patent_id_sha256": COHORT_SORTED_2016, "patent_count": 303049},
               "inputs": [], "outputs": outputs, "counts": counts, "qa": {"synthetic_test_fixture": True},
               "network_fingerprint_sha256": "f" * 64}
    path = folder / "NETWORK_RECEIPT.json"
    path.write_text(json.dumps(receipt, indent=1, sort_keys=True), encoding="utf-8")
    return path


def _expectation(folder: Path, layer: str, graph_type: str, outputs: list, counts: dict) -> dict:
    receipt = folder / "NETWORK_RECEIPT.json"
    return {"source": "sidecar_network", "network_layer": layer, "window_id": WINDOW, "graph_type": graph_type,
            "network_dir": str(folder), "receipt_path": str(receipt), "receipt_sha256": _sha(receipt),
            "files": {Path(o["path"]).name: {k: o[k] for k in ("path", "sha256", "bytes")} for o in outputs},
            **counts, "network_fingerprint_sha256": "f" * 64}


def sidecar_one_mode(folder: Path, adj: dict, layer: str = "CPC_subclass_projection") -> dict:
    """Write NODES/EDGES + receipt and load through harness shb_graph_sidecar.load_sidecar_graph."""
    import shb_graph_sidecar as sidecar

    folder.mkdir(parents=True, exist_ok=True)
    n = len(adj)
    ids = [f"n{i:03d}" for i in range(n)]
    pairs = sorted((a, b) for a in range(n) for b in adj[a] if a < b)
    degree = [len(adj[i]) for i in range(n)]
    _write(folder / "NODES.parquet", {"node_index": list(range(n)), "node_id": ids, "membership_count": [1] * n,
                                      "degree": degree, "strength_count": degree})
    _write(folder / "EDGES.parquet", {"u": [a for a, _ in pairs], "v": [b for _, b in pairs],
                                      "shared_patent_count": [1] * len(pairs)})
    outputs = [_record(folder / "EDGES.parquet", len(pairs)), _record(folder / "NODES.parquet", n)]
    counts = {"node_count": n, "edge_count": len(pairs), "isolate_count": degree.count(0),
              "max_degree": max(degree, default=0), "arc_count": None, "incidence_rows": None}
    _receipt(folder, layer, "one_mode_undirected", outputs, counts)
    return sidecar.load_sidecar_graph(_expectation(folder, layer, "one_mode_undirected", outputs, counts))


def sidecar_two_mode(folder: Path, Lmap: dict, layer: str = "assignee_patent_incidence") -> dict:
    """Write NODES/INCIDENCE + receipt (actors with >= 1 patent) and load through the harness loader."""
    import shb_graph_sidecar as sidecar

    folder.mkdir(parents=True, exist_ok=True)
    actors = sorted(a for a in Lmap if Lmap[a])
    ids = [f"a{i:03d}" for i in range(len(actors))]
    inc = sorted((f"p{str(p)}", i) for i, a in enumerate(actors) for p in Lmap[a])
    degree = [len(Lmap[a]) for a in actors]
    _write(folder / "NODES.parquet", {"node_index": list(range(len(ids))), "node_id": ids, "membership_count": degree,
                                      "degree": degree, "strength_count": degree})
    _write(folder / "INCIDENCE.parquet", {"patent_id": [p for p, _ in inc], "node_index": [i for _, i in inc]})
    outputs = [_record(folder / "INCIDENCE.parquet", len(inc)), _record(folder / "NODES.parquet", len(ids))]
    counts = {"node_count": len(ids), "edge_count": len(inc), "isolate_count": 0,
              "max_degree": max(degree, default=0), "arc_count": None, "incidence_rows": len(inc)}
    _receipt(folder, layer, "two_mode", outputs, counts)
    return sidecar.load_sidecar_graph(_expectation(folder, layer, "two_mode", outputs, counts))


# ------------------------------------------------------------------------------------------------ interface

def check_interface(method: str, declared: tuple[str, ...], graph_type: str, unit_level: str) -> None:
    """Frozen-interface validation through harness shb_plugin.load_plugin + layer domain gate of the harness."""
    import shb_plugin as plug

    module = plug.load_plugin(S / "methods" / f"{method}.py", S / "methods")
    assert module.METHOD_ID == method
    assert plug.declared_layers(module) == list(declared)
    assert plug.declared_graph_type(module) == graph_type
    assert plug.unit_level(module) == unit_level
    for layer in declared:
        assert plug.layer_domain_block(module, layer, graph_type) is None
    for layer in ("assignee_projection", "inventor_projection", "CPC_patent_incidence", "inventor_patent_incidence",
                  "citation_directed", *(x for x in ("CPC_subclass_projection", "CPC_group_projection",
                                                     "assignee_patent_incidence") if x not in declared)):
        assert plug.layer_domain_block(module, layer, graph_type) is not None
    native = module.SOURCE["native_code_sha256"]
    assert native and all(len(v) == 64 for v in native.values())
    for path, sha in native.items():
        assert _sha(Path(path)) == sha
    assert module.SOURCE["lane_c1_evidence_bundle"]["sha256"] == _sha(Path(module.SOURCE["lane_c1_evidence_bundle"]["path"]))
    estimate = plug.validated_estimate(module, _estimate_graph(graph_type))
    assert estimate["est_seconds"] > 0 and estimate["est_peak_rss_bytes"] > 0


def _estimate_graph(graph_type: str) -> dict:
    rng = random.Random(5)
    if graph_type == "two_mode":
        return two_mode_graph(random_incidence(rng, 8, 6, 0.4))
    return one_mode_graph(random_adj(12, 0.4, rng))


# ------------------------------------------------------------------------------------------------ real windows

def real_graph(layer: str, window: str) -> dict:
    """Real sidecar window through the harness NetworkIndex + loader (read-only)."""
    from shb_config import load_config
    import shb_graph_sidecar as sidecar

    cfg = load_config()
    verified = sidecar.NetworkIndex(cfg).verified(layer, window)
    counts = verified["counts"]
    files = {name: {k: rec[k] for k in ("path", "sha256", "bytes")} for name, rec in sorted(verified["files"].items())}
    expectation = {"source": "sidecar_network", "network_layer": layer, "window_id": window,
                   "graph_type": verified["graph_type"], "network_dir": verified["network_dir"],
                   "receipt_path": verified["receipt_path"], "receipt_sha256": verified["receipt_sha256"], "files": files,
                   **{k: (None if counts.get(k) is None else int(counts[k]))
                      for k in ("node_count", "edge_count", "isolate_count", "max_degree", "arc_count", "incidence_rows")},
                   "network_fingerprint_sha256": verified["receipt"]["network_fingerprint_sha256"]}
    return {**sidecar.load_sidecar_graph(expectation), "window_id": window}
