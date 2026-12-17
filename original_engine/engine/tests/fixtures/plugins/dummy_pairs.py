"""TEST-ONLY pair-level dummy plugin: one row per edge via graph_level, with an attached hash-bound input."""
import hashlib
import os

import _dummy_common as C

METHOD_ID = "dummy_pairs"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "pair"
DOMAIN = {**C.DOMAIN, "requires": ["test_attached_counts"]}
PARAMETERS = {"formula": "degree product per edge"}
SOURCE = C.SOURCE
OUTPUT_COLUMNS = ["unit_id", "node_a", "node_b", "degree_product"]


def attach_domain_inputs(graph, window_id):
    path = os.environ.get("SHB_TEST_ATTACH_FILE", "")
    if not path or not os.path.isfile(path):
        raise KeyError(f"DOMAIN_INPUT_NOT_AVAILABLE:test_attached_counts:{window_id}")
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    return {**graph, "test_inputs": {"files": {"counts": {"path": path, "sha256": sha}}}}


def domain_check(graph):
    return [] if "test_inputs" in graph else ["DOMAIN_INPUT_NOT_AVAILABLE:test_attached_counts"]


def _rows(graph):
    pos = {n: i for i, n in enumerate(graph["node_ids"])}
    rows = []
    for u, v in sorted(graph["edge_pairs"]):
        rows.append({"unit_id": f"{u}|{v}", "node_a": u, "node_b": v,
                     "degree_product": graph["degree"][pos[u]] * graph["degree"][pos[v]]})
    return rows


def compute_chunk(graph, ego_indices, parameters):
    raise RuntimeError("pair-level plugin: graph_level only")


def graph_level(graph, parameters):
    C.behaviour_hooks()
    return _rows(graph)


def oracle(graph, rows, parameters, *, sample_seed=20261208):
    deg = {}
    for u, v in graph["edge_pairs"]:
        deg[u] = deg.get(u, 0) + 1
        deg[v] = deg.get(v, 0) + 1
    err = max((abs(r["degree_product"] - deg[r["node_a"]] * deg[r["node_b"]]) for r in rows), default=0)
    ok = err == 0 and len(rows) == graph["edge_count"]
    return {"status": "PASS" if ok else "FAIL", "checked_units": len(rows), "max_abs_error": float(err),
            "tolerance": 0.0, "method": "edge recount", "details": {}}


def estimate_work(graph):
    return C.estimate(graph)
