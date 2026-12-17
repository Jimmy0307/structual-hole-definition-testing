"""Reproducible all-node comparison for the 2016 CPC subgroup projection.

This is a derived comparison sidecar. It does not modify source tables or the
previously frozen CPC core/P-Q-PQ outputs.
"""
from __future__ import annotations

import hashlib
import json
import time
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr

HERE = Path(__file__).resolve().parent
REV = HERE.parent
CORE = REV / "cpc" / "group" / "NODE_LEVEL_BINARY_CORE.parquet"
PQP = HERE / "CPC_GROUP_P_Q_PQ.parquet"
OUT = HERE
METRICS = ["degree", "effective_size", "efficiency", "constraint", "P", "Q", "PQ"]
DIRECTION = {"constraint": -1.0}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    started = time.time()
    core = pd.read_parquet(CORE)
    pqp = pd.read_parquet(PQP)
    required_core = {"entity_index", "entity_id", "degree", "effective_size", "efficiency", "constraint", "P"}
    required_pqp = {"entity_index", "entity_id", "P", "Q", "PQ"}
    assert required_core <= set(core.columns), sorted(required_core - set(core.columns))
    assert required_pqp <= set(pqp.columns), sorted(required_pqp - set(pqp.columns))
    assert core.entity_index.is_unique and pqp.entity_index.is_unique
    assert core.entity_id.is_unique and pqp.entity_id.is_unique
    assert len(core) == len(pqp) == 163_939
    pqp = pqp.rename(columns={"P": "P_pair_quality"})
    df = core[["entity_index", "entity_id", "degree", "effective_size", "efficiency", "constraint", "P"]].merge(
        pqp[["entity_index", "entity_id", "P_pair_quality", "Q", "PQ"]],
        on=["entity_index", "entity_id"], how="outer", validate="one_to_one", indicator=True
    )
    assert (df._merge == "both").all()
    df = df.drop(columns="_merge")
    assert np.array_equal(df["P"].to_numpy(), df["P_pair_quality"].to_numpy())
    df = df.drop(columns="P_pair_quality")
    df["constraint"] = pd.to_numeric(df["constraint"], errors="coerce")
    df["effective_size"] = pd.to_numeric(df["effective_size"], errors="coerce")
    df["efficiency"] = pd.to_numeric(df["efficiency"], errors="coerce")
    df["Q"] = pd.to_numeric(df["Q"], errors="coerce")
    df["PQ"] = pd.to_numeric(df["PQ"], errors="coerce")

    # Exact identities of the named binary undirected variants.
    valid_es = df.degree.gt(0)
    es_identity = 1.0 + 2.0 * df.loc[valid_es, "P"] / df.loc[valid_es, "degree"]
    es_err = float(np.max(np.abs(df.loc[valid_es, "effective_size"].to_numpy() - es_identity.to_numpy())))
    valid_q = df.P.gt(0)
    pq_err = float(np.max(np.abs(df.loc[valid_q, "PQ"].to_numpy() -
                                  (df.loc[valid_q, "P"] * df.loc[valid_q, "Q"]).to_numpy())))
    assert es_err < 1e-8 and pq_err < 1e-8
    assert int(valid_q.sum()) == int(df.Q.notna().sum())
    assert int((df.P == 0).sum()) == int(df.PQ.eq(0).sum()) - int((df.P.gt(0) & df.PQ.eq(0)).sum())

    pair_rows = []
    for a, b in combinations(METRICS, 2):
        v = df[[a, b]].dropna()
        if len(v) < 2 or v[a].nunique() < 2 or v[b].nunique() < 2:
            continue
        pair_rows.append({
            "metric_a": a, "metric_b": b, "n_pairwise_valid": len(v),
            "pearson": float(pearsonr(v[a], v[b]).statistic),
            "spearman": float(spearmanr(v[a], v[b]).statistic),
            "interpretation": "descriptive association within CPC subgroup-code projection; not construct equivalence",
        })
    pd.DataFrame(pair_rows).to_csv(OUT / "CPC_GROUP_PAIRWISE_COMPARISON_20261204.csv", index=False)

    top_rows = []
    for a, b in combinations(METRICS, 2):
        v = df[["entity_id", a, b]].dropna()
        if len(v) < 2:
            continue
        n = len(v)
        for fraction in (0.01, 0.05, 0.10):
            k = max(1, int(np.ceil(fraction * n)))
            selected = []
            for metric in (a, b):
                score = v[metric] * DIRECTION.get(metric, 1.0)
                order = pd.DataFrame({"entity_id": v.entity_id, "score": score}).sort_values(
                    ["score", "entity_id"], ascending=[False, True], kind="mergesort"
                )
                selected.append(set(order.head(k).entity_id))
            inter = len(selected[0] & selected[1])
            union = len(selected[0] | selected[1])
            top_rows.append({
                "metric_a": a, "metric_b": b, "fraction": fraction, "n_pairwise_valid": n,
                "k_each": k, "jaccard_exact_k": inter / union if union else np.nan,
                "overlap_count": inter,
                "direction": f"higher-is-more for both; constraint reversed when present",
                "tie_rule": "exact k; score descending then CPC symbol ascending",
            })
    pd.DataFrame(top_rows).to_csv(OUT / "CPC_GROUP_TOP_K_OVERLAP_20261204.csv", index=False)

    degree_rows = []
    for degree, g in df.loc[df.degree.ge(2)].groupby("degree", sort=True):
        if len(g) < 3 or g.P.nunique() < 2:
            continue
        degree_rows.append({
            "degree": int(degree), "n": len(g), "spearman_P_effective_size": float(spearmanr(g.P, g.effective_size).statistic),
            "max_identity_error": float(np.max(np.abs(g.effective_size - (1.0 + 2.0 * g.P / g.degree)))),
        })
    pd.DataFrame(degree_rows).to_csv(OUT / "CPC_GROUP_DEGREE_STRATA_20261204.csv", index=False)

    summary = {
        "status": "PASS_FULL_DESCRIPTIVE_COMPARISON_OF_SAVED_2016_CPC_SUBGROUP_BINARY_OUTPUTS",
        "created_local_date": "2026-12-04",
        "network_entity_unit": "normalized CPC subgroup symbol (for example A01B49/06), not actor, organization, or CPC subclass",
        "population": "2016 non-withdrawn US utility-grant co-classification network; retrospective release identity remains unverified",
        "nodes": len(df), "edges": 8_339_697, "isolates": int(df.degree.eq(0).sum()),
        "P_positive": int(df.P.gt(0).sum()), "Q_defined": int(df.Q.notna().sum()),
        "constraint_defined": int(df.constraint.notna().sum()),
        "binary_identity_ES_1_plus_2P_over_degree_max_abs_error": es_err,
        "PQ_equals_P_times_Q_max_abs_error_on_P_positive": pq_err,
        "pairwise_rows": len(pair_rows), "top_k_rows": len(top_rows), "degree_strata_rows": len(degree_rows),
        "not_computed_in_this_artifact": ["CPC subgroup JS seven-term decomposition", "weighted/fractional CPC core", "native two-mode measures", "citation and inventor layers"],
        "inputs": {
            str(CORE.relative_to(REV)): sha256(CORE),
            str(PQP.relative_to(REV)): sha256(PQP),
        },
        "script_sha256": sha256(Path(__file__)),
        "elapsed_seconds": time.time() - started,
        "limits": ["descriptive correlations do not select a universally best SH measure", "CPC-code topology is not actor brokerage or innovation performance"],
    }
    (OUT / "CPC_GROUP_COMPARISON_RECEIPT_20261204.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
