"""Step 2: combine annual tables into the network of any window.

Counts are additive over years, so a window is simply the sum of its years.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp

from .config import ANNUAL, window_years


@dataclass(frozen=True)
class Network:
    """One undirected network. `adj` is 0/1; `count` holds shared patents; `fractional` gives each patent 1/(s-1)."""

    layer: str
    window: str
    ids: np.ndarray
    patents: np.ndarray
    adj: sp.csr_matrix
    count: sp.csr_matrix
    fractional: sp.csr_matrix

    @property
    def degree(self) -> np.ndarray:
        return np.diff(self.adj.indptr)


@lru_cache(maxsize=8)
def _table(folder: Path, name: str) -> pd.DataFrame:
    return pd.read_parquet(folder / f"{name}.parquet")


def _in_years(table: pd.DataFrame, years: tuple[int, ...]) -> pd.DataFrame:
    return table[table.year.isin(years)]


def _symmetric(u: np.ndarray, v: np.ndarray, w: np.ndarray, n: int) -> sp.csr_matrix:
    m = sp.coo_matrix((np.r_[w, w], (np.r_[u, v], np.r_[v, u])), shape=(n, n)).tocsr()
    m.sort_indices()
    return m


def _binary(m: sp.csr_matrix) -> sp.csr_matrix:
    return sp.csr_matrix((np.ones(m.nnz), m.indices.copy(), m.indptr.copy()), shape=m.shape)


def _off_diagonal(m: sp.csr_matrix) -> sp.csr_matrix:
    m = m.tocsr()
    m.setdiag(0)
    m.eliminate_zeros()
    m.sort_indices()
    return m


def technology(window: str, folder: Path = ANNUAL) -> Network:
    years = window_years(window)
    nodes = _in_years(_table(folder, "technology_nodes"), years).groupby("node_id").patents.sum().sort_index()
    edges = _in_years(_table(folder, "technology_edges"), years).groupby(["u", "v"])[["shared_patents", "fractional_weight"]].sum().reset_index()
    u, v = nodes.index.get_indexer(edges.u), nodes.index.get_indexer(edges.v)
    count = _symmetric(u, v, edges.shared_patents.values.astype(float), len(nodes))
    frac = _symmetric(u, v, edges.fractional_weight.values, len(nodes))
    return Network("technology", window, nodes.index.values.astype(object), nodes.values, _binary(count), count, frac)


def assignee(window: str, folder: Path = ANNUAL) -> Network:
    years = window_years(window)
    inc = _in_years(_table(folder, "assignee_incidence"), years)
    used, col = np.unique(inc.assignee.values, return_inverse=True)
    _, row = np.unique(inc.patent_id.values, return_inverse=True)
    b = sp.csr_matrix((np.ones(len(inc)), (row, col)), shape=(row.max() + 1, len(used)))
    members = np.asarray(b.sum(1)).ravel()
    share = np.divide(1.0, members - 1, out=np.zeros(len(members)), where=members > 1)
    count = _off_diagonal(b.T @ b)
    frac = _off_diagonal(b.T @ sp.diags(share) @ b)
    size = np.asarray(b.sum(0)).ravel().astype(np.int64)
    ids = _table(folder, "assignee_names").assignee_id.values[used]
    return Network("assignee", window, ids, size, _binary(count), count, frac)


def load(layer: str, window: str, folder: Path = ANNUAL) -> Network:
    return {"technology": technology, "assignee": assignee}[layer](window, folder)
