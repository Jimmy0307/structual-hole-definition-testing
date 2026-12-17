"""Maintainer tool: compact copy of the original run's 7,507 method comparisons.

Usage: python tools/collect_comparisons.py <V4_MEASUREMENT_AGREEMENT.csv>
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patent_holes.config import REFERENCE

KEEP = ["network_layer", "window_id", "weight_stratum", "method_a", "method_b", "family_a", "family_b", "family_relation", "score_column_a",
        "score_column_b", "orientation_a", "orientation_b", "n_common_defined", "spearman_rho_best1", "kendall_tau_b_best1",
        "reversal_frequency", "top_decile_jaccard", "mathematical_equivalence"]

if __name__ == "__main__":
    table = pd.read_csv(sys.argv[1], encoding="utf-8-sig", low_memory=False)[KEEP]
    table.to_csv(REFERENCE / "method_comparisons_7507.csv", index=False, encoding="utf-8-sig", lineterminator="\n", float_format="%.12g")
    print(table.shape)
