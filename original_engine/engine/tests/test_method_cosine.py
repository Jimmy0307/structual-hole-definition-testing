"""Tests for plugin cosine: hand-computed toys (triangle, star+isolate, path, K4), >=50 random incidences vs the
independent incidence-recount oracle, domain blocking without frozen counts, determinism."""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _cooc_cases import run_common_suite, run_negative_and_determinism, run_random_oracle  # noqa: E402

MID = "cosine"
K6 = [("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D")]
# Hand-computed: TRIANGLE s=(A3,B2,C1), c_AB=2,c_AC=1,c_BC=1, N=10; STAR s_X=3, leaves 1, N=5;
# PATH s=(A1,B2,C1), c=1, N=4; K4 one patent of 4, s=1, c=1, N=2.
EXPECTED = {
    "triangle": {("A", "B"): 2 / math.sqrt(6), ("A", "C"): 1 / math.sqrt(3), ("B", "C"): 1 / math.sqrt(2)},
    "star": {("L1", "X"): 1 / math.sqrt(3), ("L2", "X"): 1 / math.sqrt(3), ("L3", "X"): 1 / math.sqrt(3)},
    "path": {("A", "B"): 1 / math.sqrt(2), ("B", "C"): 1 / math.sqrt(2)},
    "k4": {k: 1.0 for k in K6},
}


def test_hand_computed_toys():
    run_common_suite(MID, EXPECTED)


def test_random_graphs_match_oracle():
    run_random_oracle(MID, 60)


def test_blocking_negative_cases_and_determinism():
    run_negative_and_determinism(MID)
