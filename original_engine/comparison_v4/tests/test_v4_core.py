import itertools
import unittest

import numpy as np
from scipy.stats import kendalltau

from scripts.v4_core import best_ranks, compare_scores, exact_pair_counts, inclusive_top_set


def brute_counts(a, b):
    c = d = tie_a = tie_b = tie_both = 0
    for i, j in itertools.combinations(range(len(a)), 2):
        x = np.sign(a[i] - a[j])
        y = np.sign(b[i] - b[j])
        if x == 0:
            tie_a += 1
        if y == 0:
            tie_b += 1
        if x == 0 and y == 0:
            tie_both += 1
        elif x != 0 and y != 0:
            if x == y:
                c += 1
            else:
                d += 1
    return c, d, tie_a, tie_b, tie_both


class V4CoreTests(unittest.TestCase):
    def test_direction_and_average_ties(self):
        self.assertEqual(best_ranks([9, 9, 4], "DIRECT").tolist(), [1.5, 1.5, 3.0])
        self.assertEqual(best_ranks([1, 1, 7], "INVERSE").tolist(), [1.5, 1.5, 3.0])
        with self.assertRaises(ValueError):
            best_ranks([1, 2], "NONE")

    def test_fenwick_counts_match_independent_brute_force_with_ties(self):
        rng = np.random.default_rng(61214)
        for n in range(2, 50):
            for _ in range(5):
                a = rng.integers(0, 6, size=n).astype(float)
                b = rng.integers(0, 7, size=n).astype(float)
                expected = brute_counts(a, b)
                actual = exact_pair_counts(a, b)
                self.assertEqual(
                    (actual["concordant_pairs"], actual["discordant_pairs"], actual["tie_a_pairs"],
                     actual["tie_b_pairs"], actual["tie_both_pairs"]), expected)
                self.assertEqual(int(actual["reversal_exposure"].sum()), 2 * expected[1])

    def test_rank_metrics_match_scipy_tau_b(self):
        ids = [f"n{i}" for i in range(12)]
        a = np.array([0, 0, 2, 4, 4, 5, 7, 7, 8, 9, 9, 10.0])
        b = np.array([8, 3, 3, 9, 6, 6, 5, 4, 4, 2, 1, 0.0])
        got, _, _, _ = compare_scores(ids, a, b, "DIRECT", "DIRECT")
        want = kendalltau(best_ranks(a, "DIRECT"), best_ranks(b, "DIRECT"), variant="b").statistic
        self.assertAlmostEqual(got["kendall_tau_b"], float(want), places=14)

    def test_inclusive_top_decile_keeps_all_cutoff_ties(self):
        values = [10, 9, 8, 8, 8, 7, 6, 5, 4, 3]
        selected = inclusive_top_set(values, "DIRECT", fraction=0.3)
        self.assertEqual(selected, {0, 1, 2, 3, 4})
        self.assertEqual(len(selected), 5)

    def test_large_vector_uses_compiled_path_and_keeps_integer_reversals(self):
        rng = np.random.default_rng(714)
        a = rng.integers(0, 1000, size=6001).astype(float)
        b = rng.integers(0, 1000, size=6001).astype(float)
        got, ra, rb, exposure = compare_scores([str(i) for i in range(len(a))], a, b, "DIRECT", "DIRECT")
        want = kendalltau(ra, rb, variant="b", method="asymptotic").statistic
        exact = exact_pair_counts(ra, rb)
        self.assertAlmostEqual(got["kendall_tau_b"], float(want), places=14)
        self.assertEqual(len(exposure), len(a))
        self.assertGreaterEqual(got["discordant_pairs"], 0)
        self.assertEqual(got["discordant_pairs"], exact["discordant_pairs"])
        self.assertEqual(got["concordant_pairs"] + got["discordant_pairs"], got["comparable_pairs"])


if __name__ == "__main__":
    unittest.main()
