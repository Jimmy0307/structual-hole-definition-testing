"""Step 3a: measures that look at one node and its contacts.

Notation: k contacts; S the 0/1 ties among them; p_ij = 1/k_i; n(a,c) = number of nodes tied to both a and c.
Undefined values stay empty. A node without contacts has no constraint at all: scoring it 0 would rank it as the best broker.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd
import scipy.sparse as sp

from .networks import Network


def constraint_bounds(k: int) -> tuple[float, float]:
    """Smallest value 1/k and the conjectured largest value (Everett & Borgatti 2020, Eq. 4)."""
    if k < 8:
        return 1 / k, (2 * k - 1) ** 2 / k ** 3
    return 1 / k, (k + 1) ** 2 * (k * k + 4 * k - 4) / (4 * k ** 4)


def weighted_constraint(weights: np.ndarray, among: np.ndarray, strength: np.ndarray) -> tuple[float, float]:
    """Burt constraint with tie weights, and the concentration of those weights (sum of squared shares)."""
    p = weights / weights.sum()
    via = p @ (among / strength[:, None])
    return float(((p + via) ** 2).sum()), float((p ** 2).sum())


def closure_terms(s: np.ndarray, deg: np.ndarray) -> dict[str, float]:
    """Constraint and its parts (Burt 1992; Everett & Borgatti 2020; Johnson & Sasson 2026 terms 4-7)."""
    k = len(deg)
    x = s / (k * deg[:, None])
    via = x.sum(0)
    c = (1 / k + via) ** 2
    total = float(c.sum())
    squares = float((x ** 2).sum())
    linked = float(((s @ x) * x).sum())
    share = c / total
    return {"constraint": total, "constraint_size": 1 / k, "constraint_density": float(2 * via.sum() / k),
            "constraint_hierarchy": float((via ** 2).sum()), "js_term5": squares, "js_term7": linked,
            "js_term6": float((via ** 2).sum()) - squares - linked,
            "hierarchy": float((share * np.log(k * share)).sum() / math.log(k)) if k > 1 else np.nan}


def hole_terms(s: np.ndarray, shared: np.ndarray, deg: np.ndarray) -> dict[str, float]:
    """Counts and depths of the holes among the contacts (Borgatti & Everett 2026; Burt 2015; Everett & Borgatti 2005)."""
    k = len(deg)
    gap = np.triu(s == 0, 1)
    n = shared[gap]
    holes = int(gap.sum())
    inside = (s @ s)[gap]
    depth = (1 - s) * (deg[:, None] - s - shared) / deg[:, None]
    np.fill_diagonal(depth, 0)
    ties = k * (k - 1) // 2 - holes
    pq, rsh = float((1 / n).sum()), float(depth.sum() / 2)
    pairs = k * (k - 1) / 2
    return {"P": holes, "PQ": pq, "Q": pq / holes if holes else np.nan, "exclusive_holes": int((n == 1).sum()),
            "effective_size": k - 2 * ties / k, "efficiency": 1 - 2 * ties / k ** 2, "redundancy": 2 * ties / k,
            "density": ties / pairs if k > 1 else np.nan, "ego_betweenness": float((1 / (1 + inside)).sum()),
            "RSH": rsh, "RSH_average": rsh / pairs if k > 1 else np.nan}


def fill_isolates(table: pd.DataFrame) -> pd.DataFrame:
    """Convention of the original study: without contacts, sums are 0 and normalized constraint is 1; the rest is undefined."""
    sums = ["degree", "P", "PQ", "exclusive_holes", "RSH", "redundancy", "ego_betweenness", "strength_count", "strength_fractional"]
    filled = table.assign(**{c: table[c].fillna(0) for c in sums}, constraint_normalized=table.constraint_normalized.fillna(1))
    return filled.astype({"degree": np.int64, "P": np.int64, "exclusive_holes": np.int64})


def ego_table(net: Network) -> pd.DataFrame:
    """All ego measures, one row per node."""
    a, deg = net.adj, net.degree.astype(float)
    two = (a @ a).tocsr()
    ish_strength = deg ** 2 + a @ deg
    valued = {"count": net.count, "fractional": net.fractional}
    strength = {name: np.asarray(m.sum(1)).ravel() for name, m in valued.items()}
    rows = []
    for i in np.flatnonzero(deg > 0):
        nb = a.indices[a.indptr[i]:a.indptr[i + 1]]
        s, d = a[nb][:, nb].toarray(), deg[nb]
        k = len(nb)
        row = {"node_id": net.ids[i], "degree": k, **closure_terms(s, d), **hole_terms(s, two[nb][:, nb].toarray(), d)}
        low, high = constraint_bounds(k)
        row |= {"constraint_minimum": low, "constraint_maximum": high,
                "constraint_normalized": 1.0 if k == 1 else (row["constraint"] - low) / (high - low),
                "ISH": weighted_constraint(deg[i] + d, s * (d[:, None] + d), ish_strength[nb])[0]}
        for name, total in strength.items():
            m = valued[name]
            row[f"strength_{name}"] = total[i]
            row[f"constraint_{name}"], row[f"tie_concentration_{name}"] = weighted_constraint(
                m.data[m.indptr[i]:m.indptr[i + 1]], m[nb][:, nb].toarray(), total[nb])
        rows.append(row)
    base = pd.DataFrame({"node_id": net.ids, "patents": net.patents})
    return fill_isolates(base.merge(pd.DataFrame(rows), on="node_id", how="left"))


def pair_table(net: Network, population: int) -> pd.DataFrame:
    """Similarity of linked pairs; used only as simple controls. `population` = patents in the window."""
    up = sp.triu(net.count, 1).tocoo()
    c, a, b = up.data, net.patents[up.row].astype(float), net.patents[up.col].astype(float)
    return pd.DataFrame({"node_a": net.ids[up.row], "node_b": net.ids[up.col], "shared_patents": c.astype(np.int64),
                         "Jaccard": c / (a + b - c), "cosine": c / np.sqrt(a * b), "inclusion_index": c / np.minimum(a, b),
                         "association_strength": c / (a * b), "O_over_E_independence": c * population / (a * b)})
