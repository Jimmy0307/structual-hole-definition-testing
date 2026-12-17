"""Corrected resource preflight for CPC subclass JS7; computes no scores."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import scipy.sparse as sp

HERE = Path(__file__).resolve().parent
REV = HERE.parents[1]
SRC = REV / "cpc" / "subclass"
SEED = 20261204
SAMPLE = 3000


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    a = sp.load_npz(SRC / "projection_binary_csr.npz").tocsr()
    deg = np.diff(a.indptr)
    directed = np.column_stack((np.repeat(np.arange(a.shape[0]), deg), a.indices))
    rng = np.random.default_rng(SEED)
    chosen = rng.choice(len(directed), size=min(SAMPLE, len(directed)), replace=False)
    sampled = []
    for ix in chosen:
        i, j = map(int, directed[ix])
        ni = a.indices[a.indptr[i]:a.indptr[i + 1]]
        nj = a.indices[a.indptr[j]:a.indptr[j + 1]]
        mids = np.intersect1d(ni, nj, assume_unique=True)
        if len(mids):
            induced_edges = a[mids, :][:, mids].nnz // 2
            set_intersection_scan = int(sum(min(int(deg[q]), len(mids)) for q in mids))
        else:
            induced_edges = set_intersection_scan = 0
        sampled.append((len(mids), int(induced_edges), set_intersection_scan))
    x = np.asarray(sampled, dtype=np.int64)
    total_directed = len(directed)
    scale = total_directed / len(x)
    # The independent triple-loop oracle iterates ego alter j, then q and h
    # among alters, skipping the diagonal and q=h; exact count from degrees.
    exact_oracle_triples = int(np.sum(deg * np.maximum(deg - 1, 0) * np.maximum(deg - 2, 0)))
    out = {
        "status": "PASS_CORRECTED_RESOURCE_PREFLIGHT_ONLY_NO_JS7_METRICS_COMPUTED",
        "supersedes": "JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204.json for the mislabeled reference-loop estimate only",
        "layer": "CPC subclass symbol graph",
        "nodes": int(a.shape[0]), "undirected_edges": int(a.nnz // 2), "directed_edges": int(total_directed),
        "sample_n": len(x), "seed": SEED,
        "mean_common_neighbor_set": float(x[:, 0].mean()),
        "p95_common_neighbor_set": float(np.quantile(x[:, 0], 0.95)),
        "mean_induced_undirected_edges_in_common_neighbor_set": float(x[:, 1].mean()),
        "estimated_total_optimized_common_set_adjacency_scans": int(round(x[:, 2].mean() * scale)),
        "exact_independent_reference_triple_loop_iterations": exact_oracle_triples,
        "source_hash": sha(SRC / "projection_binary_csr.npz"),
        "script_sha256": sha(Path(__file__)),
        "interpretation": "The common-set scan estimate is sampled. The independent cubic oracle count is exact from the full node-degree sequence. No metric values were computed.",
    }
    dest = HERE / "JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204_V2.json"
    dest.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
