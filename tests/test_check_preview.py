"""Checks for the read-only pre-match review."""
import io
import unittest
from contextlib import redirect_stdout

from scripts.check_preview import (
    POOL_KEYS, check_draft, check_order, market_checks, matched_scores, parse_score,
    score_checks, score_weights, totals_check,
)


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
        self.assertIn("两队为何都难破门", report)
        self.assertNotIn("客队被零封", report)

    def test_score_weights_include_other_outcomes_and_handle_ties(self):
        self.assertEqual(len(set(POOL_KEYS)), 31)
        crs = dict.fromkeys(POOL_KEYS, "20")
        crs.update(s01s01="10", s01s02="10", s00s00f="1", updateTime="09:30")
        report = score_weights(crs, (1, 2), (0, 0))
        for item in ("1:2 6.1%（第1）", "0:0 3.0%（第3）", "1:0", "0:1", "1:1 6.1%（第1）"):
            self.assertIn(item, report)
        self.assertIn("4:4未单列", score_weights(crs, (4, 4), (2, 1)))
        for bad in (None, "-", 0, "NaN"):
            crs["s1sa"] = bad
            self.assertNotIn("%", score_weights(crs, (1, 1), (0, 0)))

    def test_score_pool_requires_unique_date_and_time(self):
        m = dict(matchNumStr="周五007", matchDate="2026-12-19", matchTime="01:00:00", crs={"s00s00": 15})
        rows = [dict(m, matchDate="2026-12-26")]
        jc = {"value": {"matchInfoList": [{"subMatchList": rows}]}}
        self.assertIsNone(matched_scores(jc, "周五007", self.game))
        rows.append(m)
        self.assertEqual(matched_scores(jc, "周五007", self.game), m["crs"])
        rows.append(m)
        self.assertIsNone(matched_scores(jc, "周五007", self.game))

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

    def test_totals_water_only_on_same_main_line(self):
        self.game["daxiao"] = {"2.5": {"n": 3}, "2.75": {"n": 12, "over": .9, "under": 1}}
        self.old["daxiao"] = {"2.75": {"n": 13, "over": 1, "under": .85}}
        report = totals_check(self.game, self.old)
        self.assertIn("本次2.75球（12家）大/小水 0.9/1", report)
        self.assertIn("同盘大水-0.100，小水+0.150", report)
        self.assertNotIn("%", report)
        self.old["daxiao"]["2.75"].pop("under")
        self.assertIn("小水缺价", totals_check(self.game, self.old))
        self.old["daxiao"]["3.0"] = {"n": 14, "over": .99, "under": .85}
        self.assertIn("降盘，不比较水位差", totals_check(self.game, self.old))
        self.assertIn("升盘，不比较水位差", totals_check(self.old, self.game))
        self.assertNotIn("同盘", totals_check(self.game, self.old))

    def test_totals_tie_missing_and_wrong_match(self):
        self.assertIn("主盘缺失", totals_check(self.game))
        self.game["daxiao"] = {"2.5": {"n": 4}, "3": {"n": 4}}
        self.old["daxiao"] = {"2.5": {"n": 8, "over": .9, "under": .9}}
        self.assertIn("家数并列", totals_check(self.game, self.old))
        self.assertIn("变动未知", totals_check(self.game, self.old))
        self.assertNotIn("上次", totals_check(self.game, dict(self.old, fid="02")))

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
