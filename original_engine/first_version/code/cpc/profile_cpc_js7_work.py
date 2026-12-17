"""Bounded work-profile for the exact CPC JS7 reference loop; no metric run."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import scipy.sparse as sp

HERE = Path(__file__).resolve().parent
GRAPH = HERE / "group" / "projection_binary_csr.npz"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    a = sp.load_npz(GRAPH).tocsr()
    a.sort_indices()
    n, directed_edges = a.shape[0], a.nnz
    sample_n = min(3000, directed_edges)
    rng = np.random.default_rng(20261204)
    positions = rng.choice(directed_edges, size=sample_n, replace=False)
    ego_rows = np.searchsorted(a.indptr, positions, side="right") - 1
    induced_undirected = []
    common_sizes = []
    for pos, ego in zip(positions, ego_rows):
        alter = int(a.indices[pos])
        ego_neighbors = a.indices[a.indptr[ego]:a.indptr[ego + 1]]
        alter_neighbors = a.indices[a.indptr[alter]:a.indptr[alter + 1]]
        common = np.intersect1d(ego_neighbors, alter_neighbors, assume_unique=True)
        common_sizes.append(len(common))
        induced_directed = 0
        for q in common:
            q_neighbors = a.indices[a.indptr[q]:a.indptr[q + 1]]
            induced_directed += np.intersect1d(q_neighbors, common, assume_unique=True).size
        induced_undirected.append(induced_directed // 2)
    common_sizes = np.asarray(common_sizes, dtype=np.int64)
    induced_undirected = np.asarray(induced_undirected, dtype=np.int64)
    mean_induced = float(induced_undirected.mean())
    total_induced_estimate = int(round(mean_induced * directed_edges))
    receipt = {
        "status": "RESOURCE_PREFLIGHT_BLOCKED_NO_FULL_JS7_RUN",
        "date_local": "2026-12-04",
        "network": "2016 CPC subgroup-code binary undirected projection; O_j=1",
        "nodes": n, "undirected_edges": directed_edges // 2, "directed_csr_edges": directed_edges,
        "input_graph_sha256": sha256(GRAPH),
        "reference": "metrics_v2.py:score; exact term T7 loops over edges induced in the common-neighbor sets for each directed graph edge",
        "preflight": {
            "seed": 20261204, "sampled_directed_edges": sample_n,
            "mean_common_neighbors_per_sampled_edge": float(common_sizes.mean()),
            "p95_common_neighbors_per_sampled_edge": float(np.quantile(common_sizes, .95)),
            "mean_induced_undirected_edges_inside_common_neighbor_set": mean_induced,
            "median_induced_undirected_edges_inside_common_neighbor_set": int(np.median(induced_undirected)),
            "p95_induced_undirected_edges_inside_common_neighbor_set": float(np.quantile(induced_undirected, .95)),
            "estimated_induced_undirected_edge_pairs_over_all_directed_edges": total_induced_estimate,
            "corresponding_nested_membership_iterations_approx": 2 * total_induced_estimate,
            "estimator_note": "Uniform sample of directed CSR edges; resource-planning estimate only, not an exact operation count or metric result; no confidence interval calculated.",
        },
        "decision": "Do not start a full run with the current Python reference loop: the sample implies hundreds of billions of nested membership iterations. No CPC JS7 values are claimed.",
        "available_partial": ["all-node CPC binary core", "all-node CPC P/Q/PQ", "all-node descriptive comparison receipt"],
        "not_run": ["CPC JS7", "CPC weighted/fractional variants", "CPC native two-mode measures"],
        "script_sha256": sha256(Path(__file__)),
        "limitations": ["sampled cost estimate only", "no approximation accepted", "does not change completed binary core or P/Q/PQ"],
    }
    out = HERE / "JS7_RESOURCE_PREFLIGHT_20261204.json"
    out.write_text(json.dumps(receipt, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
