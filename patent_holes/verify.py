"""Step 4: compare this independent implementation with the accepted results of the original run, node by node."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import LAYERS, REFERENCE, RESULTS
from .ego_measures import pair_table
from .measure import SCORES, scores
from .networks import load

TOLERANCE = 1e-8


def relative_gap(ours: pd.Series, theirs: pd.Series) -> float:
    """Largest |difference| / max(1, |value|); infinite when one side is undefined and the other is not."""
    a, b = ours.astype(float).values, theirs.astype(float).values
    if (np.isnan(a) != np.isnan(b)).any():
        return float("inf")
    return float(np.nanmax(np.abs(a - b) / np.maximum(1, np.abs(b)), initial=0))


def compare(layer: str, windows: list[str]) -> tuple[pd.DataFrame, list[tuple[str, str, str]]]:
    """One row per window and measure, plus the (network, window, measure) combinations that were not computed here."""
    skipped: list[tuple[str, str, str]] = []
    reference = pd.read_parquet(REFERENCE / f"accepted_{layer}.parquet")
    rows = []
    for window, theirs in reference.groupby("window"):
        if window not in windows:
            continue
        if not (SCORES / layer / f"{window}.parquet").is_file():
            skipped.append((layer, window, "whole window"))
            continue
        ours = scores(layer, window).set_index("node_id")
        theirs = theirs.set_index("node_id")
        same_nodes = set(ours.index) == set(theirs.index)
        for column in theirs.columns.drop("window"):
            if column not in ours:
                skipped.append((layer, window, column))
            elif theirs[column].notna().any():
                gap = relative_gap(ours[column].reindex(theirs.index), theirs[column]) if same_nodes else float("inf")
                rows.append((layer, window, column, len(theirs), gap))
            elif ours[column].notna().any():
                skipped.append((layer, window, f"{column} (no accepted result)"))
    return pd.DataFrame(rows, columns=["network", "window", "measure", "nodes", "largest_gap"]), skipped


def compare_pairs() -> pd.DataFrame:
    theirs = pd.read_parquet(REFERENCE / "accepted_technology_pairs_2017.parquet").set_index(["node_a", "node_b"])
    population = int(pd.read_csv(RESULTS.parent / "data" / "annual" / "cohort.csv").set_index("year").patents[2017])
    ours = pair_table(load("technology", "year_2017"), population).set_index(["node_a", "node_b"]).reindex(theirs.index)
    return pd.DataFrame([("technology", "year_2017", c, len(theirs), relative_gap(ours[c], theirs[c])) for c in theirs],
                        columns=["network", "window", "measure", "nodes", "largest_gap"])


def run(windows: list[str]) -> bool:
    """True only when every requested window was measured and every comparison agrees."""
    parts = [compare(layer, windows) for layer in LAYERS]
    skipped = [item for _, missing in parts for item in missing]
    table = pd.concat([*(rows for rows, _ in parts), compare_pairs()], ignore_index=True)
    table["ok"] = table.largest_gap <= TOLERANCE
    RESULTS.mkdir(exist_ok=True)
    table.to_csv(RESULTS / "verification.csv", index=False, lineterminator="\n")
    summary = table.groupby(["network", "measure"]).agg(windows=("window", "nunique"), largest_gap=("largest_gap", "max"), ok=("ok", "all"))
    print(summary.to_string())
    pd.DataFrame(skipped, columns=["network", "window", "measure"]).to_csv(RESULTS / "verification_not_compared.csv", index=False, lineterminator="\n")
    print(f"{len(skipped)} combinations were not computed here and not compared; see results/verification_not_compared.csv")
    print(f"{int(table.ok.sum())} / {len(table)} comparisons agree within {TOLERANCE}")
    unmeasured = [item for item in skipped if item[2] == "whole window"]
    if unmeasured:
        print(f"NOT VERIFIED: {len(unmeasured)} windows have no scores; run the 'measure' step first")
    return bool(table.ok.all()) and not unmeasured
