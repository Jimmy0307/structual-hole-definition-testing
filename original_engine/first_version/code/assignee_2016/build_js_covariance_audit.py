"""Additive population covariance audit for saved 2016 assignee JS terms."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "NODE_LEVEL_METRIC_COMPARISON.parquet"
TERMS = [f"js{i}" for i in range(1, 8)]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main() -> None:
    df = pd.read_parquet(SOURCE)
    if not set(TERMS + ["degree", "constraint"]) <= set(df.columns):
        raise ValueError("Required saved node-level terms are missing")
    all_results = []
    output_hashes = {}
    for label, mask in [("nonisolates", df.degree.gt(0)), ("degree_ge2", df.degree.ge(2))]:
        sub = df.loc[mask, TERMS + ["constraint"]]
        x = sub[TERMS].to_numpy(dtype=np.float64)
        c_saved = sub.constraint.to_numpy(dtype=np.float64)
        if not np.isfinite(x).all() or not np.isfinite(c_saved).all():
            raise ValueError(f"Unexpected undefined score in {label}")
        c_sum = x.sum(axis=1)
        max_error = float(np.max(np.abs(c_sum - c_saved)))
        var_c = float(np.var(c_saved, ddof=0))
        cov = np.cov(x, rowvar=False, ddof=0)
        cov_to_total = cov.sum(axis=1)
        identity_error = float(abs(cov_to_total.sum() - var_c))
        if max_error > 1e-12 or identity_error > 1e-12:
            raise ArithmeticError(f"Covariance identity failed for {label}")
        rows = []
        for i in range(7):
            for j in range(7):
                rows.append({
                    "population": label, "term_i": f"T{i+1}", "term_j": f"T{j+1}",
                    "covariance_population_ddof0": float(cov[i, j]),
                    # Full symmetric covariance matrix: its cells sum to Var(C).
                    "cell_share_of_var_constraint": float(cov[i, j] / var_c) if var_c else None,
                    "is_diagonal_variance": i == j,
                })
        out = HERE / f"JS_FULL_COVARIANCE_{label.upper()}_20261204.csv"
        pd.DataFrame(rows).to_csv(out, index=False)
        output_hashes[out.name] = sha256(out)
        all_results.append({
            "population": label, "n": len(sub), "variance_constraint_ddof0": var_c,
            "sum_covariance_matrix": float(cov.sum()),
            "max_node_constraint_reconstruction_error": max_error,
            "covariance_identity_error": identity_error,
            "term_covariance_attribution_share": (cov_to_total / var_c).tolist(),
            "diagonal_variance_share": (np.diag(cov) / var_c).tolist(),
            "total_off_diagonal_interaction_share": float((cov.sum() - np.trace(cov)) / var_c),
            "matrix_sha256": output_hashes[out.name],
        })
    receipt = {
        "status": "PASS_SAVED_TERM_POPULATION_COVARIANCE_AND_INTERACTION_IDENTITY",
        "source": str(SOURCE), "source_sha256": sha256(SOURCE),
        "population_covariance_convention": "ddof=0; nodes are sampling units",
        "formula": "Var(sum_r T_r)=sum_{r,s} Cov(T_r,T_s); share_r=Cov(T_r,C)/Var(C)",
        "interpretation": "signed descriptive covariance attribution, not causal effect; full symmetric matrix retains cross-term interactions",
        "results": all_results,
        "script_sha256": sha256(Path(__file__)),
    }
    out = HERE / "JS_COVARIANCE_AUDIT_RECEIPT_20261204.json"
    out.write_text(json.dumps(receipt, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == "__main__":
    main()
