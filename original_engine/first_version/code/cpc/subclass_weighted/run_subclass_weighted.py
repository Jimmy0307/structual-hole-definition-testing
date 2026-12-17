"""Checkpointed 2016 CPC subclass weighted constraint and effective size.

Count and fractional projection scores are calculated for every subclass node.
Only local ego-neighbor matrices are materialized; no dense full graph is made.
The seven-term JS decomposition has a separate resource status and is not
claimed by this script.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
import math

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.stats import pearsonr, spearmanr

HERE = Path(__file__).resolve().parent
REV = HERE.parents[1]
SRC = REV / "cpc" / "subclass"
BATCH = 50


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def weighted_row(w: sp.csr_matrix, strength: np.ndarray, max_tie: np.ndarray, i: int) -> dict:
    lo, hi = w.indptr[i], w.indptr[i + 1]
    alters = w.indices[lo:hi]
    k = len(alters)
    if k == 0:
        return {"degree": 0, "strength": 0.0, "constraint": np.nan,
                "effective_size": np.nan, "efficiency": np.nan}
    p_ego = np.asarray(w[i, alters].toarray()).ravel() / strength[i]
    # This is the ego-induced alter matrix only, at most 620 x 620 here.
    local_w = w[alters, :][:, alters].toarray()
    p_rows = np.divide(local_w, strength[alters, None], out=np.zeros_like(local_w), where=strength[alters, None] > 0)
    indirect = p_ego @ p_rows
    constraint = float(np.sum((p_ego + indirect) ** 2))
    m_rows = np.divide(local_w, max_tie[alters, None], out=np.zeros_like(local_w), where=max_tie[alters, None] > 0)
    effective_size = float(k - np.sum(m_rows @ p_ego))
    return {"degree": k, "strength": float(strength[i]), "constraint": constraint,
            "effective_size": effective_size, "efficiency": effective_size / k}


def compute_variant(name: str, w: sp.csr_matrix, labels: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    checkpoint_dir = HERE / "checkpoints" / name
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    n = w.shape[0]
    strength = np.asarray(w.sum(axis=1)).ravel()
    max_tie = np.asarray(w.max(axis=1).toarray()).ravel()
    completed = []
    for start in range(0, n, BATCH):
        stop = min(n, start + BATCH)
        ckpt = checkpoint_dir / f"nodes_{start:04d}_{stop:04d}.parquet"
        if ckpt.exists():
            old = pd.read_parquet(ckpt)
            if old.entity_index.tolist() == list(range(start, stop)) and (old.variant == name).all():
                completed.append(ckpt)
                continue
            ckpt.unlink()
        rows = []
        for i in range(start, stop):
            rows.append({"entity_index": i, "variant": name, **weighted_row(w, strength, max_tie, i)})
        part = pd.DataFrame(rows).merge(labels, on="entity_index", validate="one_to_one")
        tmp = ckpt.with_suffix(".tmp.parquet")
        part.to_parquet(tmp, index=False)
        os.replace(tmp, ckpt)
        completed.append(ckpt)
        (checkpoint_dir / "CHECKPOINT.json").write_text(json.dumps({
            "variant": name, "nodes_total": n, "completed_through_exclusive": stop,
            "batch_size": BATCH, "status": "RUNNING_CHECKPOINTED",
        }, indent=2) + "\n", encoding="utf-8")
    result = pd.concat([pd.read_parquet(f) for f in completed], ignore_index=True).sort_values("entity_index")
    if len(result) != n or result.entity_index.tolist() != list(range(n)):
        raise ArithmeticError("Variant checkpoints do not cover the node universe exactly once")
    result.to_parquet(HERE / f"CPC_SUBCLASS_{name.upper()}_WEIGHTED_CORE.parquet", index=False)
    return result, {"nodes": n, "checkpoint_batches": len(completed), "batch_size": BATCH}


def main() -> None:
    started = time.time()
    HERE.mkdir(parents=True, exist_ok=True)
    b = sp.load_npz(SRC / "incidence_csr.npz").tocsr()
    count_w = sp.load_npz(SRC / "projection_weighted_csr.npz").tocsr().astype(np.float64)
    binary = sp.load_npz(SRC / "projection_binary_csr.npz").tocsr()
    labels = pd.read_parquet(SRC / "entity_labels.parquet")[["entity_index", "entity_id"]]
    if b.shape != (303_049, 665) or len(labels) != 665:
        raise ValueError("Unexpected CPC subclass incidence dimensions")
    count_w.sort_indices(); binary.sort_indices()
    frac_path = HERE / "projection_fractional_csr.npz"
    if frac_path.exists():
        frac_w = sp.load_npz(frac_path).tocsr()
    else:
        sizes = np.diff(b.indptr).astype(np.float64)
        scale = np.divide(1.0, sizes - 1.0, out=np.zeros_like(sizes), where=sizes > 1)
        weighted_b = sp.diags(scale, format="csr") @ b.astype(np.float64)
        frac_w = (b.T.astype(np.float64) @ weighted_b).tocsr()
        frac_w.setdiag(0); frac_w.eliminate_zeros(); frac_w.sum_duplicates(); frac_w.sort_indices()
        sp.save_npz(frac_path, frac_w)
    if not ((count_w > 0).astype(np.int8).nnz == binary.nnz == (frac_w > 0).astype(np.int8).nnz):
        raise ArithmeticError("Weighted support differs from the saved binary graph")
    core = pd.read_parquet(SRC / "NODE_LEVEL_METRIC_COMPARISON.parquet")[[
        "entity_index", "constraint", "effective_size", "efficiency"
    ]]
    results = {}
    progress = {}
    for name, w in [("count", count_w), ("fractional_per_patent_1_over_s_minus_1", frac_w)]:
        d, p = compute_variant(name, w.tocsr(), labels)
        d = d.merge(core.rename(columns={"constraint": "binary_constraint",
                                         "effective_size": "binary_effective_size",
                                         "efficiency": "binary_efficiency"}),
                    on="entity_index", validate="one_to_one")
        results[name] = d
        progress[name] = p

    # Independent sparse-matrix reference on five degree-stratified nodes.
    # Constraint uses a full-graph normalized sparse product, then restricts
    # its outer sum to the ego's direct alters as Burt's definition requires.
    # Effective size uses an alternate column-sum contraction. This avoids
    # rebuilding a dense Python object graph for the reference check.
    parity = {}
    for name, w in [("count", count_w), ("fractional_per_patent_1_over_s_minus_1", frac_w)]:
        strength = np.asarray(w.sum(axis=1)).ravel()
        max_tie = np.asarray(w.max(axis=1).toarray()).ravel()
        eligible = sorted((int(i) for i in range(w.shape[0]) if w.indptr[i + 1] > w.indptr[i]),
                          key=lambda i: (int(w.indptr[i + 1] - w.indptr[i]), i))
        positions = sorted({round((len(eligible) - 1) * q) for q in (0.0, 0.25, 0.5, 0.75, 1.0)})
        targets = [eligible[pos] for pos in positions]
        d = results[name].set_index("entity_index")
        inv_strength = np.divide(1.0, strength, out=np.zeros_like(strength), where=strength > 0)
        normalized = (sp.diags(inv_strength, format="csr") @ w).tocsr()
        errors_c = []
        errors_es = []
        for i in targets:
            lo, hi = w.indptr[i], w.indptr[i + 1]
            alters = w.indices[lo:hi]
            k = len(alters)
            ego_row = normalized.getrow(i)
            path_row = (ego_row @ normalized).tocsr()
            total_row = (ego_row[:, alters] + path_row[:, alters]).tocsr()
            ref_c = float(np.dot(total_row.data, total_row.data))

            p_ego = np.asarray(w[i, alters].toarray()).ravel() / strength[i]
            local_w = w[alters, :][:, alters].toarray()
            m_rows = np.divide(local_w, max_tie[alters, None], out=np.zeros_like(local_w), where=max_tie[alters, None] > 0)
            ref_es = float(k - np.dot(p_ego, m_rows.sum(axis=0)))
            errors_c.append(abs(float(d.loc[i, "constraint"]) - ref_c))
            errors_es.append(abs(float(d.loc[i, "effective_size"]) - ref_es))
        max_c = max(errors_c)
        max_es = max(errors_es)
        parity[name] = {
            "reference_nodes": len(targets),
            "degree_positions": [int(w.indptr[i + 1] - w.indptr[i]) for i in targets],
            "reference": "SciPy full-graph sparse P@P constraint; alternate ES column-sum contraction",
            "max_constraint_error": max_c,
            "max_effective_size_error": max_es,
        }
        if max(max_c, max_es) > 1e-10:
            raise ArithmeticError(f"Sparse reference parity failed for {name}: C={max_c}, ES={max_es}")

    compare = []
    top_k = []
    for name, d in results.items():
        for metric in ("constraint", "effective_size", "efficiency"):
            v = d[[metric, f"binary_{metric}"]].dropna()
            compare.append({
                "variant": name, "metric": metric, "n": len(v),
                "pearson_vs_binary": float(pearsonr(v[metric], v[f"binary_{metric}"]).statistic),
                "spearman_vs_binary": float(spearmanr(v[metric], v[f"binary_{metric}"]).statistic),
            })
            top = d[["entity_id", metric, f"binary_{metric}"]].dropna().copy()
            n = len(top)
            direction = -1.0 if metric == "constraint" else 1.0
            for fraction in (0.01, 0.05, 0.10):
                k = max(1, int(math.ceil(fraction * n)))
                sets = []
                for score_col in (f"binary_{metric}", metric):
                    ranked = top[["entity_id", score_col]].rename(columns={score_col: "score"})
                    ranked["score"] = direction * ranked["score"]
                    ranked = ranked.sort_values(["score", "entity_id"], ascending=[False, True], kind="mergesort")
                    sets.append(set(ranked.head(k).entity_id))
                overlap = len(sets[0] & sets[1])
                union = len(sets[0] | sets[1])
                top_k.append({
                    "variant": name, "metric": metric, "fraction": fraction, "n": n, "k_each": k,
                    "overlap_count": overlap, "jaccard_exact_k": overlap / union if union else np.nan,
                    "direction": "higher-is-more; constraint reversed",
                    "tie_rule": "exact k; transformed score descending then CPC subclass symbol ascending",
                })
    compare_path = HERE / "CPC_SUBCLASS_WEIGHTED_VS_BINARY.csv"
    pd.DataFrame(compare).to_csv(compare_path, index=False)
    top_k_path = HERE / "CPC_SUBCLASS_WEIGHTED_TOP_K_OVERLAP.csv"
    pd.DataFrame(top_k).to_csv(top_k_path, index=False)
    count_path = HERE / "CPC_SUBCLASS_COUNT_WEIGHTED_CORE.parquet"
    frac_out_path = HERE / "CPC_SUBCLASS_FRACTIONAL_PER_PATENT_1_OVER_S_MINUS_1_WEIGHTED_CORE.parquet"
    outputs = [count_path, frac_out_path, compare_path, top_k_path, frac_path]
    receipt = {
        "status": "PASS_FULL_2016_CPC_SUBCLASS_COUNT_AND_FRACTIONAL_WEIGHTED_BURT_CORE",
        "network_entity_unit": "CPC subclass symbol",
        "nodes": 665, "incidence_patents": int(b.shape[0]), "incidence_nnz": int(b.nnz),
        "binary_edges": int(binary.nnz // 2), "count_weighted_edges": int(count_w.nnz // 2),
        "fractional_weighted_edges": int(frac_w.nnz // 2),
        "isolates": int(np.sum(np.diff(binary.indptr) == 0)),
        "variants": ["co-assignment count", "fractional 1/(subclass_count-1) per patent"],
        "formula": "p_ij=w_ij/strength_i; constraint=sum_j(p_ij+sum_q p_iq*p_qj)^2; ES=sum_j(1-sum_q p_iq*w_jq/max_x w_jx); efficiency=ES/degree",
        "fractional_projection_identity": "B.T @ diag(1/(s_p-1), with s_p<=1 mapped to 0) @ B; diagonal removed",
        "checkpoint_batches": progress,
        "independent_sparse_reference_parity": parity,
        "comparison_with_binary": compare,
        "top_k_overlap_with_binary": top_k,
        "JS7_status": "NOT_RUN",
        "source_hashes": {
            "incidence": sha(SRC / "incidence_csr.npz"),
            "count_projection": sha(SRC / "projection_weighted_csr.npz"),
            "binary_projection": sha(SRC / "projection_binary_csr.npz"),
            "labels": sha(SRC / "entity_labels.parquet"),
            "binary_core": sha(SRC / "NODE_LEVEL_METRIC_COMPARISON.parquet"),
        },
        "output_hashes": {f.name: sha(f) for f in outputs},
        "script_sha256": sha(Path(__file__)),
        "elapsed_seconds": time.time() - started,
        "limitations": ["CPC subclass layer only", "seven-term JS decomposition not computed", "not a result for CPC subgroup-code graph or behavior"],
    }
    (HERE / "CPC_SUBCLASS_WEIGHTED_CORE_RECEIPT.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
