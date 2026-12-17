"""Deterministic, read-only ranking analysis primitives for SHB V4."""
from __future__ import annotations

from collections import Counter
from math import ceil, comb, sqrt
from typing import Iterable

import numpy as np


class Fenwick:
    def __init__(self, size: int) -> None:
        self.tree = [0] * (size + 1)

    def add(self, zero_index: int, value: int = 1) -> None:
        i = zero_index + 1
        while i < len(self.tree):
            self.tree[i] += value
            i += i & -i

    def prefix(self, exclusive_end: int) -> int:
        """Count values in compressed positions [0, exclusive_end)."""
        total = 0
        i = exclusive_end
        while i:
            total += self.tree[i]
            i -= i & -i
        return total


def best_ranks(scores: Iterable[float], orientation: str) -> np.ndarray:
    """Average ranks with rank 1 meaning the method's preferred end."""
    values = np.asarray(list(scores), dtype=np.float64)
    if orientation == "DIRECT":
        ordered = -values
    elif orientation == "INVERSE":
        ordered = values
    else:
        raise ValueError(f"unsupported score orientation: {orientation}")
    if not np.isfinite(ordered).all():
        raise ValueError("best_ranks requires finite scores")
    order = np.argsort(ordered, kind="mergesort")
    ranks = np.empty(len(values), dtype=np.float64)
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and ordered[order[end]] == ordered[order[start]]:
            end += 1
        average_rank = ((start + 1) + end) / 2.0
        ranks[order[start:end]] = average_rank
        start = end
    return ranks


def _value_groups(values: np.ndarray) -> list[np.ndarray]:
    order = np.argsort(values, kind="mergesort")
    result: list[np.ndarray] = []
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and values[order[end]] == values[order[start]]:
            end += 1
        result.append(order[start:end])
        start = end
    return result


def exact_pair_counts(rank_a: Iterable[float], rank_b: Iterable[float]) -> dict[str, int | float]:
    """Exact tie-aware concordance counts and per-node reversal exposure in O(n log n)."""
    a = np.asarray(list(rank_a), dtype=np.float64)
    b = np.asarray(list(rank_b), dtype=np.float64)
    if len(a) != len(b):
        raise ValueError("rank vectors must have equal lengths")
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("rank vectors must be finite")
    n = len(a)
    if n < 2:
        return {
            "n_pairs_total": comb(n, 2), "concordant_pairs": 0, "discordant_pairs": 0,
            "tie_a_pairs": 0, "tie_b_pairs": 0, "tie_both_pairs": 0,
            "comparable_pairs": 0, "reversal_exposure": np.zeros(n, dtype=np.int64),
        }

    b_values = np.unique(b)
    b_codes = np.searchsorted(b_values, b)
    groups_a = _value_groups(a)
    groups_b = _value_groups(b)
    tie_a = sum(comb(len(g), 2) for g in groups_a)
    tie_b = sum(comb(len(g), 2) for g in groups_b)
    joint = Counter(zip(a.tolist(), b.tolist()))
    tie_both = sum(comb(count, 2) for count in joint.values())

    concordant = 0
    discordant = 0
    prior = 0
    bit = Fenwick(len(b_values))
    exposure = np.zeros(n, dtype=np.int64)
    for group in groups_a:
        for row in group:
            code = int(b_codes[row])
            concordant += bit.prefix(code)
            prior_not_greater = bit.prefix(code + 1)
            discordant += prior - prior_not_greater
            exposure[row] += prior - prior_not_greater
        for row in group:
            bit.add(int(b_codes[row]))
            prior += 1

    later = 0
    bit = Fenwick(len(b_values))
    for group in reversed(groups_a):
        for row in group:
            code = int(b_codes[row])
            exposure[row] += bit.prefix(code)
        for row in group:
            bit.add(int(b_codes[row]))
            later += 1

    n0 = comb(n, 2)
    comparable = n0 - tie_a - tie_b + tie_both
    if concordant + discordant != comparable:
        raise AssertionError("Fenwick concordance count failed tie reconciliation")
    return {
        "n_pairs_total": n0, "concordant_pairs": concordant,
        "discordant_pairs": discordant, "tie_a_pairs": tie_a,
        "tie_b_pairs": tie_b, "tie_both_pairs": tie_both,
        "comparable_pairs": comparable, "reversal_exposure": exposure,
    }


def inclusive_top_set(scores: Iterable[float], orientation: str, fraction: float = 0.10) -> set[int]:
    values = np.asarray(list(scores), dtype=np.float64)
    if orientation not in {"DIRECT", "INVERSE"}:
        raise ValueError(f"unsupported score orientation: {orientation}")
    finite = np.isfinite(values)
    indices = np.flatnonzero(finite)
    if not len(indices):
        return set()
    k = max(1, ceil(fraction * len(indices)))
    valid = values[indices]
    if orientation == "DIRECT":
        cutoff = np.partition(valid, len(valid) - k)[len(valid) - k]
        chosen = indices[valid >= cutoff]
    else:
        cutoff = np.partition(valid, k - 1)[k - 1]
        chosen = indices[valid <= cutoff]
    return set(map(int, chosen))


def compare_scores(
    ids: list[str], scores_a: Iterable[float], scores_b: Iterable[float],
    orientation_a: str, orientation_b: str, top_fraction: float = 0.10,
) -> tuple[dict[str, int | float], np.ndarray, np.ndarray, np.ndarray]:
    """Compare aligned scores and return summary, ranks, and exact reversal exposures."""
    a = np.asarray(list(scores_a), dtype=np.float64)
    b = np.asarray(list(scores_b), dtype=np.float64)
    if len(ids) != len(a) or len(a) != len(b):
        raise ValueError("ids and score vectors must have equal lengths")
    valid = np.isfinite(a) & np.isfinite(b)
    source_positions = np.flatnonzero(valid)
    ids_valid = [ids[i] for i in source_positions]
    a = a[valid]
    b = b[valid]
    ra = best_ranks(a, orientation_a)
    rb = best_ranks(b, orientation_b)
    n0 = comb(len(ra), 2)
    tie_a = sum(comb(int(k), 2) for k in np.unique(ra, return_counts=True)[1])
    tie_b = sum(comb(int(k), 2) for k in np.unique(rb, return_counts=True)[1])
    both_counts = Counter(zip(ra.tolist(), rb.tolist()))
    tie_both = sum(comb(count, 2) for count in both_counts.values())
    comparable = n0 - tie_a - tie_b + tie_both
    if len(ra) <= 5000:
        counts = exact_pair_counts(ra, rb)
        c = int(counts["concordant_pairs"])
        d = int(counts["discordant_pairs"])
        exposure = np.asarray(counts["reversal_exposure"], dtype=np.int64)
        tie_a = int(counts["tie_a_pairs"])
        tie_b = int(counts["tie_b_pairs"])
        tie_both = int(counts["tie_both_pairs"])
        comparable = int(counts["comparable_pairs"])
        tau_b = (c - d) / sqrt(max(1, (n0 - tie_a) * (n0 - tie_b))) if (n0 - tie_a) and (n0 - tie_b) else float("nan")
    else:
        # SciPy's compiled Kendall implementation is O(n log n). Recover the
        # integer discordance count from tau-b and exact tie counts.
        from scipy.stats import kendalltau

        tau_b = float(kendalltau(ra, rb, variant="b", method="asymptotic").statistic)
        denominator = sqrt(max(0, (n0 - tie_a) * (n0 - tie_b)))
        signed_difference = int(round(tau_b * denominator)) if np.isfinite(tau_b) else 0
        d = int(round((comparable - signed_difference) / 2))
        c = comparable - d
        exposure = np.zeros(len(ra), dtype=np.int64)
    rho = float(np.corrcoef(ra, rb)[0, 1]) if len(ra) > 1 and np.std(ra) and np.std(rb) else float("nan")
    top_a_local = inclusive_top_set(a, orientation_a, top_fraction)
    top_b_local = inclusive_top_set(b, orientation_b, top_fraction)
    top_union = top_a_local | top_b_local
    top_j = len(top_a_local & top_b_local) / len(top_union) if top_union else float("nan")
    delta = np.abs(ra - rb) / len(ra) if len(ra) else np.asarray([], dtype=float)
    summary = {
        "n_common_defined": len(ra), "n_pairs_total": n0,
        "concordant_pairs": c, "discordant_pairs": d,
        "tie_a_pairs": tie_a, "tie_b_pairs": tie_b, "tie_both_pairs": tie_both,
        "comparable_pairs": comparable,
        "reversal_frequency": d / (c + d) if c + d else float("nan"),
        "reversal_rate_all_pairs": d / n0 if n0 else float("nan"),
        "mean_abs_percentile_rank_gap": float(delta.mean()) if len(delta) else float("nan"),
        "median_abs_percentile_rank_gap": float(np.median(delta)) if len(delta) else float("nan"),
        "spearman_rho": rho, "kendall_tau_b": tau_b,
        "top_a_n": len(top_a_local), "top_a_pct": 100 * len(top_a_local) / len(ra) if len(ra) else float("nan"),
        "top_b_n": len(top_b_local), "top_b_pct": 100 * len(top_b_local) / len(ra) if len(ra) else float("nan"),
        "top_jaccard": top_j,
    }
    return summary, ra, rb, exposure
