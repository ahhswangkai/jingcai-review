"""Regression checks for the two-score pre-match review."""
import unittest

from scripts.check_preview import POOL_KEYS, comparison_scores, score_checks, score_weights


class ScoreDistributionTest(unittest.TestCase):
    def setUp(self):
        self.crs = dict.fromkeys(POOL_KEYS, "20")
        self.crs.update(s1sh="2", s02s00="10")

    def test_both_sides_share_one_denominator_without_assigning_other_scores(self):
        report = score_weights(self.crs, (2, 0), (2, 1))
        # In units of 1/20 there are 29 exact-score units and 12 in other pools.
        self.assertIn("主队 14.6%/14.6%/17.1%/24.4%", report)
        self.assertIn("客队 17.1%/14.6%/14.6%/24.4%", report)
        self.assertIn("三项其他共29.3%未分配", report)
        self.assertIn("2:0 4.9%（第2）", report)
        self.assertIn("1:1 2.4%（第3）", report)

    def test_change_only_the_fixed_team_in_both_directions(self):
        self.assertEqual(comparison_scores((2, 0), (2, 1)), [(1, 0), (1, 1), (3, 0), (3, 1)])
        self.assertEqual(comparison_scores((0, 2), (1, 2)), [(0, 1), (1, 1), (0, 3), (1, 3)])
        self.assertEqual(comparison_scores((2, 1), (1, 2)), [])
        self.assertIn("少进一球和多进一球", " ".join(score_checks((2, 0), (2, 1))))

    def test_zero_goals_do_not_produce_negative_or_duplicate_scores(self):
        self.assertEqual(comparison_scores((0, 1), (0, 2)), [(1, 1), (1, 2)])
        self.assertEqual(comparison_scores((0, 0), (1, 0)), [(0, 1), (1, 1)])

    def test_out_of_pool_comparisons_remain_unpriced(self):
        report = score_weights(self.crs, (5, 0), (5, 2))
        self.assertIn("6:0未单列", report)
        self.assertIn("6:2未单列", report)
        del self.crs["s1sa"]
        self.assertNotIn("%", score_weights(self.crs, (2, 0), (2, 1)))
