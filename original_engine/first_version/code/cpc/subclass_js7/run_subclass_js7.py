"""Checkpointed JS26 Eq. 4 O=1 decomposition on CPC subclass graphs."""
from __future__ import annotations

import hashlib
import json
import math
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.stats import pearsonr, spearmanr

HERE = Path(__file__).resolve().parent
REV = HERE.parents[1]
SRC = REV / "cpc" / "subclass"
WEIGHTED = REV / "cpc" / "subclass_weighted"
ALGORITHM_ID = "JS26_EQ4_O1_CPC_SUBCLASS_V1"
BATCH = 50
TERMS = [f"T{i}" for i in range(1, 8)]


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def to_graph(w: sp.csr_matrix) -> dict[int, dict[int, float]]:
    graph: dict[int, dict[int, float]] = {}
    for i in range(w.shape[0]):
        lo, hi = w.indptr[i], w.indptr[i + 1]
        graph[i] = {int(j): float(v) for j, v in zip(w.indices[lo:hi], w.data[lo:hi])}
    return graph


def decompose(g: dict[int, dict[int, float]], i: int) -> list[float]:
    alters = set(g[i])
    k = len(alters)
    if not k:
        return [float("nan")] * 7
    strength = {u: float(sum(g[u].values())) for u in {i, *alters}}

    def p(u: int, v: int) -> float:
        return g[u].get(v, 0.0) / strength[u] if strength[u] else 0.0

    ego_p = [p(i, j) for j in alters]
    t = [1.0 / k, k * float(np.var(ego_p, ddof=0)), 0.0, 0.0, 0.0, 0.0, 0.0]
    for j in alters:
        mids = alters.intersection(g[j])
        x = {q: p(i, q) * p(q, j) for q in mids}
        t[3] += 2.0 * p(i, j) * sum(x.values())
        diagonal = sum(v * v for v in x.values())
        t[4] += diagonal
        connected_pairs = 0.0
        for q in mids:
            for r in set(g[q]).intersection(mids):
                if q < r:
                    connected_pairs += 2.0 * x[q] * x[r]
        t[6] += connected_pairs
        t[5] += sum(x.values()) ** 2 - diagonal - connected_pairs
    return t


def oracle(g: dict[int, dict[int, float]], i: int) -> list[float]:
    """Independent cubic expansion of Eq. 4 for low-degree oracle egos."""
    alters = sorted(g[i])
    k = len(alters)
    if not k:
        return [float("nan")] * 7
    strength = {u: float(sum(g[u].values())) for u in {i, *alters}}

    def p(u: int, v: int) -> float:
        return g[u].get(v, 0.0) / strength[u] if strength[u] else 0.0

    ego_p = [p(i, j) for j in alters]
    t = [1.0 / k, k * float(np.var(ego_p, ddof=0)), 0.0, 0.0, 0.0, 0.0, 0.0]
    for j in alters:
        for q in alters:
            if q == j:
                continue
            t[3] += 2.0 * p(i, j) * p(i, q) * p(q, j)
            t[4] += (p(i, q) * p(q, j)) ** 2
            for h in alters:
                if h == j or h == q:
                    continue
                term = p(i, q) * p(q, j) * p(i, h) * p(h, j)
                t[6 if h in g[q] else 5] += term
    return t


def compute_variant(name: str, w: sp.csr_matrix, labels: pd.DataFrame, source_hash: str) -> pd.DataFrame:
    g = to_graph(w)
    checkpoint_dir = HERE / "checkpoints_v1" / name
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    n = w.shape[0]
    pieces = []
    for start in range(0, n, BATCH):
        stop = min(n, start + BATCH)
        path = checkpoint_dir / f"nodes_{start:04d}_{stop:04d}.parquet"
        meta_path = checkpoint_dir / f"nodes_{start:04d}_{stop:04d}.json"
        valid = False
        if path.exists() and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            cached = pd.read_parquet(path)
            valid = (
                meta.get("algorithm_id") == ALGORITHM_ID
                and meta.get("source_hash") == source_hash
                and cached.entity_index.tolist() == list(range(start, stop))
                and (cached.variant == name).all()
            )
        if valid:
            pieces.append(cached)
            continue
        rows = []
        for i in range(start, stop):
            vals = decompose(g, i)
            rows.append({"entity_index": i, "variant": name, **{f"t{j+1}": vals[j] for j in range(7)}})
        part = pd.DataFrame(rows)
        tmp = path.with_suffix(".tmp.parquet")
        part.to_parquet(tmp, index=False)
        os.replace(tmp, path)
        meta_path.write_text(json.dumps({
            "algorithm_id": ALGORITHM_ID, "variant": name,
            "source_hash": source_hash, "node_start": start,
            "node_stop_exclusive": stop, "nodes_total": n,
        }, indent=2) + "\n", encoding="utf-8")
        pieces.append(part)
    out = pd.concat(pieces, ignore_index=True).sort_values("entity_index")
    if len(out) != n or out.entity_index.tolist() != list(range(n)):
        raise ArithmeticError(f"Checkpoint coverage failure for {name}")
    out["degree"] = np.diff(w.indptr)[out.entity_index.to_numpy(dtype=np.int64)]
    return out.merge(labels, on="entity_index", validate="one_to_one")


def main() -> None:
    started = time.time()
    labels = pd.read_parquet(SRC / "entity_labels.parquet")[["entity_index", "entity_id"]]
    binary = sp.load_npz(SRC / "projection_binary_csr.npz").tocsr()
    count = sp.load_npz(SRC / "projection_weighted_csr.npz").tocsr().astype(np.float64)
    fractional = sp.load_npz(WEIGHTED / "projection_fractional_csr.npz").tocsr().astype(np.float64)
    if binary.shape != (665, 665) or count.shape != binary.shape:
        raise ValueError("Unexpected CPC subclass graph shape")

    specs = [
        ("binary", binary, SRC / "NODE_LEVEL_METRIC_COMPARISON.parquet", "constraint"),
        ("count", count, WEIGHTED / "CPC_SUBCLASS_COUNT_WEIGHTED_CORE.parquet", "constraint"),
        ("fractional", fractional, WEIGHTED / "CPC_SUBCLASS_FRACTIONAL_PER_PATENT_1_OVER_S_MINUS_1_WEIGHTED_CORE.parquet", "constraint"),
    ]
    all_results = {}
    reference = {}
    sources = {}
    for name, w, core_path, constraint_col in specs:
        source_path = {
            "binary": SRC / "projection_binary_csr.npz",
            "count": SRC / "projection_weighted_csr.npz",
            "fractional": WEIGHTED / "projection_fractional_csr.npz",
        }[name]
        sources[name] = sha(source_path)
        d = compute_variant(name, w, labels, sources[name])
        core = pd.read_parquet(core_path)[["entity_index", constraint_col]].rename(columns={constraint_col: "core_constraint"})
        d = d.merge(core, on="entity_index", validate="one_to_one")
        term_sum = d[[f"t{i}" for i in range(1, 8)]].sum(axis=1, min_count=7)
        eligible = d.core_constraint.notna()
        err = float(np.max(np.abs(term_sum[eligible] - d.loc[eligible, "core_constraint"])))
        if err > 1e-10:
            raise ArithmeticError(f"JS7 reconstruction failed for {name}: {err}")

        ego_ids = sorted(
            (int(i) for i in range(w.shape[0]) if w.indptr[i + 1] > w.indptr[i]),
            key=lambda i: (int(w.indptr[i + 1] - w.indptr[i]), i),
        )[:5]
        g = to_graph(w)
        ref_errors = []
        for i in ego_ids:
            got = [float(d.loc[d.entity_index == i, f"t{j}"] .iloc[0]) for j in range(1, 8)]
            expected = oracle(g, i)
            ref_errors.extend(abs(a - b) for a, b in zip(got, expected))
        max_ref_err = max(ref_errors, default=0.0)
        if max_ref_err > 1e-10:
            raise ArithmeticError(f"Independent cubic JS7 oracle failed for {name}: {max_ref_err}")

        output = HERE / f"JS7_{name.upper()}_NODE_LEVEL.parquet"
        d.to_parquet(output, index=False)
        all_results[name] = d
        reference[name] = {
            "nodes_checked": len(ego_ids), "oracle_entity_indices": ego_ids,
            "oracle_degrees": [len(g[i]) for i in ego_ids],
            "max_term_absolute_error": max_ref_err,
            "max_seven_term_reconstruction_error": err,
            "node_output": output.name,
            "node_output_sha256": sha(output),
        }

    cov_rows = []
    for name, d in all_results.items():
        term_cols = [f"t{i}" for i in range(1, 8)]
        for population, mask in (("nonisolates", d.degree.gt(0)), ("degree_ge2", d.degree.ge(2))):
            subset = d.loc[mask]
            cov = subset[term_cols].cov(ddof=0)
            var_c = float(subset.core_constraint.var(ddof=0))
            reconstruction = float(cov.to_numpy().sum())
            if abs(reconstruction - var_c) > 1e-10:
                raise ArithmeticError(f"Covariance identity failed {name}/{population}")
            for a in term_cols:
                for b in term_cols:
                    cov_rows.append({
                        "variant": name, "population": population, "n": len(subset),
                        "term_a": a, "term_b": b,
                        "covariance": float(cov.loc[a, b]),
                        "variance_constraint": var_c,
                        "covariance_identity_error": reconstruction - var_c,
                    })
    covariance_path = HERE / "JS7_COVARIANCE_AUDIT_V2.csv"
    pd.DataFrame(cov_rows).to_csv(covariance_path, index=False)

    compare_rows = []
    b = all_results["binary"].set_index("entity_index")
    for weighted_name in ("count", "fractional"):
        wres = all_results[weighted_name].set_index("entity_index")
        for metric in ["core_constraint", *[f"t{i}" for i in range(1, 8)]]:
            v = pd.concat([b[metric].rename("binary"), wres[metric].rename("weighted")], axis=1).dropna()
            corr_defined = v.binary.nunique() > 1 and v.weighted.nunique() > 1
            compare_rows.append({
                "variant": weighted_name, "metric": metric, "n": len(v),
                "pearson_binary_vs_weighted": float(pearsonr(v.binary, v.weighted).statistic) if corr_defined else None,
                "spearman_binary_vs_weighted": float(spearmanr(v.binary, v.weighted).statistic) if corr_defined else None,
                "correlation_status": "DEFINED" if corr_defined else "UNDEFINED_CONSTANT_OR_SINGLETON_SERIES",
            })
    comparison_path = HERE / "JS7_BINARY_VS_WEIGHTED_COMPARISON.csv"
    pd.DataFrame(compare_rows).to_csv(comparison_path, index=False)

    receipt = {
        "status": "PASS_FULL_2016_CPC_SUBCLASS_BINARY_COUNT_AND_FRACTIONAL_JS7_O1",
        "algorithm_id": ALGORITHM_ID,
        "source_definition": "Johnson and Sasson (2026), Eq. (4), O_j=1; population variance across ego alters",
        "network_entity_unit": "CPC subclass symbol",
        "nodes": 665, "nonisolates": int(np.sum(np.diff(binary.indptr) > 0)),
        "variants": ["binary", "co-assignment count weighted", "fractional 1/(subclass_count-1) weighted"],
        "checkpoint_batches_per_variant": math.ceil(binary.shape[0] / BATCH),
        "resource_preflight": "cpc/subclass_weighted/JS7_SUBCLASS_RESOURCE_PREFLIGHT_20261204_V2.json",
        "independent_cubic_oracle": reference,
        "covariance_populations": {"nonisolates": 664, "degree_ge2": int(np.sum(np.diff(binary.indptr) >= 2))},
        "covariance_audit": covariance_path.name,
        "binary_vs_weighted_comparison": comparison_path.name,
        "comparison_rows": compare_rows,
        "source_hashes": {
            "binary_projection": sha(SRC / "projection_binary_csr.npz"),
            "count_projection": sha(SRC / "projection_weighted_csr.npz"),
            "fractional_projection": sha(WEIGHTED / "projection_fractional_csr.npz"),
            "labels": sha(SRC / "entity_labels.parquet"),
            "binary_core": sha(SRC / "NODE_LEVEL_METRIC_COMPARISON.parquet"),
            "count_core": sha(WEIGHTED / "CPC_SUBCLASS_COUNT_WEIGHTED_CORE.parquet"),
            "fractional_core": sha(WEIGHTED / "CPC_SUBCLASS_FRACTIONAL_PER_PATENT_1_OVER_S_MINUS_1_WEIGHTED_CORE.parquet"),
        },
        "covariance_output_sha256": sha(covariance_path),
        "comparison_output_sha256": sha(comparison_path),
        "script_sha256": sha(Path(__file__)),
        "elapsed_seconds": time.time() - started,
        "limitations": [
            "CPC subclass graph only; CPC subgroup-code JS7 remains resource-blocked and uncomputed",
            "classification topology, not actor-level brokerage behavior",
            "covariance attribution is descriptive, not causal",
        ],
    }
    receipt_path = HERE / "JS7_CPC_SUBCLASS_RECEIPT_V2.json"
    receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
