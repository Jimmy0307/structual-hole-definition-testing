"""Source worked examples for ego_betweenness: Everett & Borgatti (2005), Social Networks 27, journal pp. 33-34
(PDF pp. 3-4), Sec. 3 'Computing ego network betweenness' and Sec. 4 'Betweenness and ego betweenness'."""
import pytest

from _burt_test_support import load_plugin, make_graph, run_all

P = load_plugin("ego_betweenness")

# Adjacency matrix printed on journal p. 33 (PDF p. 3); ego is row/column 1 (index 0 here).
EB05_A = (
    (0, 1, 1, 1, 1),
    (1, 0, 1, 0, 0),
    (1, 1, 0, 1, 0),
    (1, 0, 1, 0, 0),
    (1, 0, 0, 0, 0),
)


def _graph_from_matrix(matrix):
    n = len(matrix)
    assert all(matrix[i][j] == matrix[j][i] and matrix[i][i] == 0 for i in range(n) for j in range(n))
    return make_graph(n, [(i, j) for i in range(n) for j in range(i + 1, n) if matrix[i][j]])


def test_eb05_worked_example_is_3_5():
    """p. 34: non-zero entries of A^2[1-A] above the diagonal are 2, 1, 1, 1; sum of reciprocals = 3.5."""
    g = _graph_from_matrix(EB05_A)
    rows = run_all(P, g)
    assert rows[0]["ego_betweenness"] == pytest.approx(3.5, abs=1e-15)
    assert P.oracle(g, rows, P.PARAMETERS)["status"] == "PASS"


@pytest.mark.parametrize("n,p", [(2, 3), (4, 2), (5, 6)])
def test_eb05_star_joined_to_complete_graph(n, p):
    """p. 34: star with ego at the centre and n leaves, every leaf joined to every vertex of K_p:
    ego betweenness = n(n-1)/2 regardless of p (the K_p vertices lie outside ego's network)."""
    leaves = list(range(1, n + 1))
    kp = list(range(n + 1, n + 1 + p))
    edges = [(0, v) for v in leaves]
    edges += [(a, b) for i, a in enumerate(kp) for b in kp[i + 1:]]
    edges += [(v, w) for v in leaves for w in kp]
    g = make_graph(1 + n + p, edges)
    assert run_all(P, g)[0]["ego_betweenness"] == pytest.approx(n * (n - 1) / 2, abs=1e-12)
