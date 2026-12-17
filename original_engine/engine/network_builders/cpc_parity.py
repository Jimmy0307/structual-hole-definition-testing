"""Read-only parity of new year_2016 CPC outputs against the existing 2016 artifacts under R\\cpc.

The existing artifacts store scipy CSR matrices (.npz) with first-occurrence label order; they are
remapped to sorted node ids before exact comparison. Nothing under R\\cpc is written.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from cpc_inputs import R, file_record

CPC_DIR = R / "cpc"
EXPECTED = {
    "CPC_group_projection": {"dir": "group", "nodes": 163939, "edges": 8339697,
                             "binary_sha256": "9a6e2f3a2de771adc808ce3cd6d15a906e2497083baada35731d38243f586af7"},
    "CPC_subclass_projection": {"dir": "subclass", "nodes": 665, "edges": 42309,
                                "binary_sha256": "8175f1f33651eca4f55995d9117004ab3b622e1708cc97ec246a3e3b26261b5a"},
    "CPC_patent_incidence": {"dir": "group", "nodes": 163939, "incidence": 2578742, "patents": 303049},
}


def _csr(path: Path):
    with np.load(path, allow_pickle=False) as z:
        return z["data"], z["indices"].astype(np.int64), z["indptr"].astype(np.int64), tuple(int(x) for x in z["shape"])


def _rows(indptr: np.ndarray) -> np.ndarray:
    return np.repeat(np.arange(indptr.size - 1, dtype=np.int64), np.diff(indptr))


def _labels(path: Path, col: str) -> pa.Array:
    return pq.read_table(path, columns=[col])[col].combine_chunks()


def projection_parity(layer: str, out_dir: Path) -> dict:
    exp = EXPECTED[layer]
    d = CPC_DIR / exp["dir"]
    files = {k: d / k for k in ("projection_weighted_csr.npz", "projection_binary_csr.npz", "entity_labels.parquet")}
    records = [file_record(p) for p in files.values()]
    binary_sha_ok = records[1]["sha256"] == exp["binary_sha256"]
    nodes = pq.read_table(out_dir / "NODES.parquet", columns=["node_id"])["node_id"].combine_chunks()
    labels = _labels(files["entity_labels.parquet"], "entity_id")
    old_sorted = pc.take(labels, pc.sort_indices(labels))
    node_set_equal = len(labels) == len(nodes) and old_sorted.equals(nodes)
    wdata, windices, windptr, shape = _csr(files["projection_weighted_csr.npz"])
    bdata, bindices, bindptr, _ = _csr(files["projection_binary_csr.npz"])
    pattern_equal = np.array_equal(windices, bindices) and np.array_equal(windptr, bindptr) and bool(np.all(bdata == 1))
    remap = pc.index_in(labels, value_set=nodes).to_numpy(zero_copy_only=False)
    n = len(nodes)
    r = remap[_rows(windptr)].astype(np.int64)
    c = remap[windices].astype(np.int64)
    keep = r < c
    old_keys = r[keep] * n + c[keep]
    order = np.argsort(old_keys, kind="stable")
    old_keys, old_w = old_keys[order], wdata[keep][order].astype(np.int64)
    e = pq.read_table(out_dir / "EDGES.parquet")
    new_keys = e["u"].to_numpy().astype(np.int64) * n + e["v"].to_numpy()
    new_w = e["shared_patent_count"].to_numpy()
    edges_equal = np.array_equal(old_keys, new_keys)
    weights_equal = edges_equal and np.array_equal(old_w, new_w)
    ok = all([node_set_equal, pattern_equal, edges_equal, weights_equal, binary_sha_ok,
              n == exp["nodes"], new_keys.size == exp["edges"], bindices.size // 2 == exp["edges"]])
    return {"status": "PARITY_PASS_EXACT" if ok else "PARITY_FAIL", "reference_files": records,
            "reference_binary_sha256_matches_registry": binary_sha_ok,
            "reference_nodes": len(labels), "reference_edges": int(bindices.size // 2),
            "new_nodes": n, "new_edges": int(new_keys.size),
            "node_set_equal": node_set_equal, "binary_pattern_equals_weighted_pattern": pattern_equal,
            "edge_set_equal": edges_equal, "shared_patent_count_equals_reference_weight": weights_equal,
            "cohort_restriction_difference": "none (2016 ALL_UTILITY cohort = 303,049 patents = pilot source patents)"}


def incidence_parity(out_dir: Path) -> dict:
    exp = EXPECTED["CPC_patent_incidence"]
    d = CPC_DIR / exp["dir"]
    files = {k: d / k for k in ("incidence_csr.npz", "entity_labels.parquet", "patent_labels.parquet")}
    records = [file_record(p) for p in files.values()]
    data, indices, indptr, shape = _csr(files["incidence_csr.npz"])
    ents = _labels(files["entity_labels.parquet"], "entity_id")
    pats = _labels(files["patent_labels.parquet"], "patent_id")
    nodes = pq.read_table(out_dir / "NODES.parquet", columns=["node_id"])["node_id"].combine_chunks()
    inc = pq.read_table(out_dir / "INCIDENCE.parquet")
    pat_sorted = pc.take(pats, pc.sort_indices(pats))
    n = len(nodes)
    prank = pc.index_in(pats, value_set=pat_sorted).to_numpy(zero_copy_only=False).astype(np.int64)
    nmap = pc.index_in(ents, value_set=nodes).to_numpy(zero_copy_only=False).astype(np.int64)
    old = np.sort(prank[_rows(indptr)] * n + nmap[indices])
    new_rank = pc.index_in(inc["patent_id"], value_set=pat_sorted)
    new_missing = int(new_rank.null_count)
    new = new_rank.to_numpy(zero_copy_only=False).astype(np.int64) * n + inc["node_index"].to_numpy() if not new_missing else np.zeros(0)
    equal = new_missing == 0 and np.array_equal(old, new)
    ok = equal and bool(np.all(data == 1)) and old.size == exp["incidence"] and len(pats) == exp["patents"] and n == exp["nodes"]
    return {"status": "PARITY_PASS_EXACT" if ok else "PARITY_FAIL", "reference_files": records,
            "reference_incidence_nnz": int(old.size), "new_incidence_rows": int(inc.num_rows),
            "reference_patents": len(pats), "reference_nodes": len(ents), "new_nodes": n,
            "incidence_pair_set_equal": equal, "new_patents_missing_from_reference": new_missing,
            "cohort_restriction_difference": "none (2016 ALL_UTILITY cohort = 303,049 patents = pilot source patents)"}


def parity_2016(layer: str, out_dir: Path) -> dict:
    if layer == "CPC_patent_incidence":
        return incidence_parity(out_dir)
    return projection_parity(layer, out_dir)
