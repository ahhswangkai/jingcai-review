"""Checks for the read-only pre-match review."""
import io
import unittest
from contextlib import redirect_stdout

from scripts.check_preview import check_draft, check_order, market_checks, parse_score, score_checks


class PreviewTest(unittest.TestCase):
    def test_shared_goals_and_clean_sheet(self):
        report = " ".join(score_checks((2, 1), (3, 1)))
        self.assertIn("客队恰进1球", report)
        self.assertIn("客队被零封", report)
        self.assertIn("主队不败", report)
        self.assertNotIn("主队恰进", report)
        self.assertEqual(score_checks((1, 0), (0, 1)), [])

    def test_two_clean_sheets_need_a_scoring_scenario(self):
        report = " ".join(score_checks((1, 0), (0, 0)))
        self.assertIn("客队破门", report)
        self.assertNotIn("客队被零封", report)

    def test_malformed_or_duplicate_scores(self):
        self.assertEqual(parse_score(" 1：2 "), parse_score("1-2"))
        for score in ("1:1/2:1", "负", "-1:1", "1:"):
            with self.assertRaises(ValueError):
                parse_score(score)
        with self.assertRaises(ValueError):
            score_checks((1, 1), (1, 1))

    def test_primary_draw_requires_all_five_steps(self):
        row = {"candidate": False, "gates": {4: (False, "主盘")}}
        with redirect_stdout(io.StringIO()):
            for missing in (None, row):
                self.assertFalse(check_draft("周五007", ["平", "1:1", "0:1"], missing))
                self.assertTrue(check_draft("周五007", ["待定", "1:1", "0:1"], missing))
                self.assertTrue(check_draft("周五007", ["主胜", "1:0", "1:1"], missing))
            self.assertTrue(check_draft("周五007", ["平", "1:1", "0:1"], {"candidate": True}))

    def setUp(self):
        self.game = dict(home="尼斯", away="图卢兹", time="2026-12-19 01:00", fid="01",
                         first_ah_line=.25, first_1x2=[2.05, 3.5, 2.93],
                         yazhi=dict(line=.25, hw=.95, aw=.85), ouzhi=dict(h=2.18, d=3.41, a=2.88))
        self.old = dict(self.game, yazhi=dict(line=.25, hw=.99, aw=.82), ouzhi=dict(h=2.25, d=3.4, a=2.75))

    def test_same_line_water_and_price_reversal(self):
        report = "\n".join(market_checks(self.game, self.old))
        for text in ["主水-0.040", "客水+0.030", "主胜-0.070（与前段反向）"]:
            self.assertIn(text, report)

    def test_different_line_water_not_compared(self):
        self.old["yazhi"]["line"] = .5
        report = "\n".join(market_checks(self.game, self.old))
        self.assertIn("退盘，不比较水位差", report)
        self.assertNotIn("主水-0.040", report)

    def test_missing_or_mismatched_previous_snapshot(self):
        self.assertIn("最近变化未知", market_checks(self.game)[-1])
        for changes in ({"fid": "02"}, {"time": "2026-12-26 01:00"}, {"home": "其他"}):
            self.assertIn("不匹配", market_checks(self.game, dict(self.old, **changes))[-1])

    def test_snapshot_order_and_sources(self):
        current = dict(source="zgzcw", fetched_at="2026-12-18T21:42:00+08:00")
        previous = dict(current, fetched_at="2026-12-18T21:21:00+08:00")
        with redirect_stdout(io.StringIO()):
            check_order(current, previous)
        for now, then in ((previous, current), (current, current), (current, dict(previous, source="other"))):
            with self.assertRaises(ValueError):
                check_order(now, then)


if __name__ == "__main__":
    unittest.main()
