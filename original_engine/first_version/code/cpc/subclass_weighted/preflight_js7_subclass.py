"""Fixed-seed operation-count preflight for CPC subclass JS seven-term work."""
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
    rng = np.random.default_rng(SEED)
    directed = np.column_stack((np.repeat(np.arange(a.shape[0]), np.diff(a.indptr)), a.indices))
    n_directed = len(directed)
    chosen = rng.choice(n_directed, size=min(SAMPLE, n_directed), replace=False)
    rows = []
    for ix in chosen:
        i, j = map(int, directed[ix])
        ni = a.indices[a.indptr[i]:a.indptr[i + 1]]
        nj = a.indices[a.indptr[j]:a.indptr[j + 1]]
        mids = np.intersect1d(ni, nj, assume_unique=True)
        if len(mids):
            induced = a[mids, :][:, mids].nnz // 2
            nested_scan = int(sum(min(len(a.indices[a.indptr[q]:a.indptr[q + 1]]), len(mids)) for q in mids))
            triple_reference = int(len(mids) ** 2)
        else:
            induced = nested_scan = triple_reference = 0
        rows.append((len(mids), int(induced), nested_scan, triple_reference))
    x = np.asarray(rows, dtype=np.int64)
    scale = n_directed / len(x)
    summary = {
        "status": "PASS_RESOURCE_PREFLIGHT_ONLY_NO_JS7_METRICS_COMPUTED",
        "layer": "CPC subclass symbol graph",
        "nodes": a.shape[0],
        "undirected_edges": a.nnz // 2,
        "directed_edges": n_directed,
        "sample_n": len(x),
        "seed": SEED,
        "mean_common_neighbor_set": float(x[:, 0].mean()),
        "p95_common_neighbor_set": float(np.quantile(x[:, 0], 0.95)),
        "mean_induced_undirected_edges_in_common_neighbor_set": float(x[:, 1].mean()),
        "estimated_total_induced_reference_edge_scans": int(round(x[:, 1].mean() * scale)),
        "estimated_total_optimized_neighbor_scan_iterations": int(round(x[:, 2].mean() * scale)),
        "estimated_total_reference_triple_iterations": int(round(x[:, 3].mean() * scale)),
        "source_hash": sha(SRC / "projection_binary_csr.npz"),
        "script_sha256": sha(Path(__file__)),
        "interpretation": "Operation-count preflight only; not a score estimate or result. Binary/count/fractional graphs share the same support, but weighted runtime may differ.",
    }
    out = HERE / "JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204.json"
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
