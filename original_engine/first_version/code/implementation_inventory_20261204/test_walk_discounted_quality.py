from itertools import combinations

import networkx as nx
import numpy as np
import pytest

from walk_discounted_quality import walk_discounted_open_gap_quality


def matrix(graph):
    return nx.to_numpy_array(graph, nodelist=sorted(graph), dtype=float)


def test_ego_deleted_path_resolvent_matches_exact_walk_series():
    graph = nx.Graph([(0, 1), (0, 2), (1, 3), (3, 2)])
    beta = 0.1
    result = walk_discounted_open_gap_quality(matrix(graph), 0, beta)
    exact_r = 1.0 / (1.0 - 2.0 * beta**2)
    assert result["open_gap_count"] == 1
    assert result["walk_redundancy"][(1, 2)] == pytest.approx(exact_r, rel=1e-12)
    assert result["pair_quality"][(1, 2)] == pytest.approx(1.0 / (1.0 + exact_r))
    reduced = matrix(graph.subgraph([1, 2, 3]))
    series = sum(beta ** (m - 2) * np.linalg.matrix_power(reduced, m)[0, 1]
                 for m in range(2, 80))
    assert result["walk_redundancy"][(1, 2)] == pytest.approx(series, abs=1e-12)


def test_disconnected_alter_pairs_have_unit_quality_and_zero_rho():
    graph = nx.star_graph(4)
    result = walk_discounted_open_gap_quality(matrix(graph), 0, 0.2)
    assert result["spectral_radius"] == 0
    assert result["open_gap_count"] == 6
    assert set(result["walk_redundancy"].values()) == {0.0}
    assert set(result["pair_quality"].values()) == {1.0}
    assert result["walk_discounted_quality"] == 6.0
    assert result["zero_spectral_radius_convention"]


def test_pairs_already_connected_are_not_brokerage_gaps():
    graph = nx.complete_graph(4)
    result = walk_discounted_open_gap_quality(matrix(graph), 0, 0.1)
    assert result["open_gap_count"] == 0
    assert result["walk_discounted_quality"] == 0


def test_spectral_bound_and_binary_undirected_contract_are_enforced():
    path = matrix(nx.Graph([(0, 1), (0, 2), (1, 3), (3, 2)]))
    with pytest.raises(ValueError, match="beta must satisfy"):
        walk_discounted_open_gap_quality(path, 0, 1.0 / np.sqrt(2.0))
    directed = np.array([[0, 1], [0, 0]], dtype=float)
    with pytest.raises(ValueError, match="undirected"):
        walk_discounted_open_gap_quality(directed, 0, 0.1)
    weighted = np.array([[0, 2], [2, 0]], dtype=float)
    with pytest.raises(ValueError, match="binary"):
        walk_discounted_open_gap_quality(weighted, 0, 0.1)

