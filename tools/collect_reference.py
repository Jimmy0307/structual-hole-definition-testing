"""Maintainer tool: copy the accepted results of the original run into compact comparison tables.

Needs the original study folder, so it is not part of the normal reproduction.
Usage: python tools/collect_reference.py <offline_supervisor_20261208 folder>
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from patent_holes.config import REFERENCE

RUN = "v4_disagreement/runs/v4_20261214_r2"
# our column -> (original method, original column)
NODE = {
    "degree": ("degree", "degree"), "strength_count": ("strength", "strength"), "P": ("P", "P"), "PQ": ("PQ", "PQ"), "Q": ("Q", "Q"),
    "constraint": ("normalized_constraint_binary", "raw_constraint"), "constraint_normalized": ("normalized_constraint_binary", "normalized_constraint"),
    "constraint_minimum": ("constraint_minimum_binary", "constraint_minimum_binary"),
    "constraint_maximum": ("constraint_maximum_conjecture_binary", "constraint_maximum_conjecture_binary"),
    "constraint_count": ("constraint_count", "constraint"), "constraint_fractional": ("constraint_fractional", "constraint"),
    "constraint_size": ("three_term_decomposition", "C_size"), "constraint_density": ("three_term_decomposition", "C_density"),
    "constraint_hierarchy": ("three_term_decomposition", "C_hierarchy"), "tie_concentration_count": ("tie_concentration_effect", "tie_concentration"),
    "js_term5": ("JS_seven_binary_O1", "t5"), "js_term6": ("JS_seven_binary_O1", "t6"), "js_term7": ("JS_seven_binary_O1", "t7"),
    "hierarchy": ("hierarchy", "hierarchy"), "efficiency": ("efficiency", "efficiency"), "redundancy": ("redundancy", "redundancy"),
    "density": ("density", "ego_density"), "ego_betweenness": ("ego_betweenness", "ego_betweenness"),
    "ISH": ("ISH_degree_weighted", "ISH"), "RSH": ("RSH_binary_sociocentric", "RSH"), "RSH_average": ("RSH_binary_sociocentric", "RSH_normalized"),
    "community": ("HIS", "community_id"), "HIS": ("HIS", "HIS_score"), "MaxD": ("MaxD_objective_restricted", "Q_decrease"),
    "Q_bypass": ("shortest_bypass_rho", "Q_bypass"), "Q_walk": ("walk_discounted_quality", "Q_walk"),
    **{f"SHCE_eta{e}_gamma{g}": (f"SHCE_GH20_dmax10_eta{str(e).replace('.', '')}_gamma{str(g).replace('.', '')}", "SHCE")
       for e in (0, 0.5) for g in (0, 0.5, 1)}}
PAIR = ("Jaccard", "cosine", "inclusion_index", "association_strength", "O_over_E_independence")


def main(source: Path) -> None:
    manifest = pd.read_csv(source / RUN / "V4_INPUT_MANIFEST.csv", encoding="utf-8-sig")
    new = manifest[manifest.status != "REUSE_ACCEPTED"]
    path = {(r.network_layer, r.method_id, r.window_id): r.result_path for r in new.itertuples()}
    REFERENCE.mkdir(exist_ok=True)
    for layer, name in (("CPC_subclass_projection", "technology"), ("assignee_projection", "assignee")):
        frames = []
        for window in sorted(new[new.network_layer == layer].window_id.unique()):
            columns = {}
            for column, (method, original) in NODE.items():
                file = path.get((layer, method, window))
                if file:
                    columns[column] = pd.read_parquet(file, columns=["node_id", original]).set_index("node_id")[original]
            table = pd.DataFrame(columns)
            if table.empty:
                continue
            linked = table[table.ISH.notna()] if name == "assignee" else table  # ISH is defined exactly for nodes with contacts
            frames.append(linked.rename_axis("node_id").reset_index().assign(window=window))
        out = pd.concat(frames, ignore_index=True)
        for c in ("community", "MaxD", "P", "degree"):
            if c in out:
                out[c] = out[c].astype("Int64")
        out.to_parquet(REFERENCE / f"accepted_{name}.parquet", compression="zstd", index=False)
        print(name, out.shape, sorted(set(NODE) - set(out.columns)))
    pairs = [pd.read_parquet(path["CPC_subclass_projection", m, w]).set_index(["node_a", "node_b"]).value.rename(m) for w in ["year_2017"] for m in PAIR]
    pd.concat(pairs, axis=1).reset_index().to_parquet(REFERENCE / "accepted_technology_pairs_2017.parquet", compression="zstd", index=False)
    keep = ["queue_id", "status", "method_id", "family_id", "network_layer", "window_id", "window_class", "result_rows", "result_sha256_actual",
            "graph_node_count", "graph_edge_count", "graph_isolate_count", "weight_contract", "score_direction", "direction_evidence"]
    manifest[keep].to_csv(REFERENCE / "all_2907_results.csv", index=False, encoding="utf-8-sig", lineterminator="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
