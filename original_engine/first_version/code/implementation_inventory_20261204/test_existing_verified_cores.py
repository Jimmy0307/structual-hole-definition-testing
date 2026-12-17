"""Small independent checks for existing source-verified native cores."""
from itertools import product
from pathlib import Path
import sys

import numpy as np
from scipy import sparse

HERE = Path(__file__).resolve().parent
REV = HERE.parent
sys.path.insert(0, str(REV / "diffusion"))
sys.path.insert(0, str(REV / "ham"))
sys.path.insert(0, str(REV / "brokerage_roles"))

from his_core import optimized_step, reference_step  # noqa: E402
from ham_sparse import make_B, objectives, assemble, EPSILON  # noqa: E402
from roles_core import overlap_path_weights, overlap_scores  # noqa: E402
from bc18_constraint_dyadic import dyadic_constraint  # noqa: E402


def test_his_source_equation_step_matches_literal_neighbor_reference():
    adjacency = sparse.csr_matrix(np.array([
        [0, 1, 0, 0], [1, 0, 1, 0], [0, 1, 0, 1], [0, 0, 1, 0]
    ], dtype=np.int8))
    membership = np.array([[1, 0], [1, 1], [0, 1], [0, 1]], dtype=bool)
    authority = np.array([0.8, 0.6, 0.9, 0.4])
    importance = np.where(membership, authority[:, None], 0.0)
    alpha = np.array([0.25, 0.35])
    expected = reference_step(adjacency, importance, alpha)
    actual = optimized_step(adjacency, importance, alpha)
    assert np.allclose(actual, expected, rtol=0, atol=1e-14)


def test_ham_continuous_objective_and_irls_matrix_match_dense_equations():
    adjacency = np.array([
        [0, 1, 1, 0], [1, 0, 1, 0], [1, 1, 0, 1], [0, 0, 1, 0]
    ], dtype=float)
    operator = make_B(sparse.csr_matrix(adjacency))
    F = np.array([[0.5, 0.5], [0.5, -0.5], [0.5, 0.5], [0.5, -0.5]])
    B = np.eye(4) - adjacency / adjacency.sum(axis=1)[:, None]
    residual = B @ F
    norms = np.linalg.norm(residual, axis=1)
    expected_plain = float(norms.sum())
    expected_smooth = float(np.sqrt(norms**2 + EPSILON).sum())
    plain, smooth = objectives(operator, F)
    weights, matrix = assemble(operator, F)
    expected_weights = 1 / (2 * np.sqrt(norms**2 + EPSILON))
    expected_matrix = B.T @ np.diag(expected_weights) @ B
    assert np.isclose(plain, expected_plain, rtol=0, atol=1e-13)
    assert np.isclose(smooth, expected_smooth, rtol=0, atol=1e-13)
    assert np.allclose(weights, expected_weights, rtol=0, atol=1e-13)
    assert np.allclose(matrix.toarray(), expected_matrix, rtol=0, atol=1e-13)


def test_bc18_eq7_returns_per_dyad_values_not_only_their_sum():
    actor_affiliations = {
        "ego": {"p", "q"}, "a": {"p", "r"}, "b": {"p"},
        "c": {"q", "r"}, "d": {"q"}, "solo": {"s"},
    }
    affiliation_actors = {
        p: {actor for actor, affiliations in actor_affiliations.items() if p in affiliations}
        for p in {p for affiliations in actor_affiliations.values() for p in affiliations}
    }
    values = dyadic_constraint(actor_affiliations, affiliation_actors, "ego")
    assert values == {"a": 0.25, "b": 0.25, "c": 0.25, "d": 0.25}
    assert sum(values.values()) == 1.0
    assert dyadic_constraint(actor_affiliations, affiliation_actors, "solo") == {}


def test_overlap26_fractional_roles_match_explicit_group_product_sum():
    membership = np.array([[0.5, 0.5], [0.0, 1.0], [1.0, 0.0]])
    paths = np.array([[0, 1, 2]], dtype=np.int32)
    values, valid, row_valid = overlap_path_weights(membership, paths)
    expected = np.zeros(5)
    for ga, gb, gc in product(range(2), repeat=3):
        mass = membership[0, ga] * membership[1, gb] * membership[2, gc]
        if ga == gb == gc:
            role = 0
        elif ga == gb:
            role = 1
        elif gb == gc:
            role = 2
        elif ga == gc:
            role = 3
        else:
            role = 4
        expected[role] += mass
    assert valid.tolist() == [True]
    assert row_valid.tolist() == [True, True, True]
    assert np.allclose(values[0], expected, rtol=0, atol=1e-14)
    scored, meta = overlap_scores(membership, paths)
    assert np.allclose(scored[1], expected, rtol=0, atol=1e-14)
    assert meta["complete"].tolist() == [True, True, True]
