"""He16 Algorithm 1 line-9 adapter; solver settings remain explicit inputs.

The paper specifies removal of the lowest-row-norm top-k spanners followed by
K-means, but the inspected source does not specify initialization, n_init,
seed, or convergence defaults. This adapter therefore accepts an estimator
rather than inventing original-paper defaults.
"""
from __future__ import annotations
import numpy as np


def cluster_after_removing_spanners(F, top_k, n_clusters, estimator):
    """Remove top_k lowest row-norm rows, then call estimator.fit_predict.

    Ties in row norm are ordered by original row index. This deterministic
    adapter reports that operational convention; it does not assert it is the
    paper's unspecified tie-breaking rule.
    """
    f=np.asarray(F,dtype=float)
    if f.ndim!=2 or not np.all(np.isfinite(f)):
        raise ValueError("F must be a finite 2-D embedding matrix")
    n=f.shape[0]
    if not isinstance(top_k,int) or not 0<=top_k<n:
        raise ValueError("top_k must leave at least one row for clustering")
    remaining_n=n-top_k
    if not isinstance(n_clusters,int) or not 1<=n_clusters<=remaining_n:
        raise ValueError("n_clusters must fit the retained rows")
    if not hasattr(estimator,"fit_predict"):
        raise TypeError("estimator must provide fit_predict")
    scores=np.linalg.norm(f,axis=1)
    order=np.lexsort((np.arange(n),scores))
    spanners=order[:top_k]
    keep=np.ones(n,dtype=bool);keep[spanners]=False
    retained=np.flatnonzero(keep)
    labels=np.asarray(estimator.fit_predict(f[retained]))
    if labels.shape!=(remaining_n,):
        raise ValueError("estimator returned the wrong number of cluster labels")
    return {"spanner_indices":spanners,"spanner_scores":scores[spanners],
            "retained_indices":retained,"cluster_labels":labels,
            "top_k":top_k,"n_clusters":n_clusters,
            "selection_rule":"ascending row norm; ties by input row index",
            "solver_configuration":"caller-supplied; source defaults not recovered"}

