"""竞彩整数让球校验、销售日归属和统计分母。"""
import unittest

from scripts.hhad_day import summarize
from scripts.settle import classify_hhad, goal_line, judge, parse_scores, settle_ticket


class HandicapDayTest(unittest.TestCase):
    def setUp(self):
        self.day = "2026-12-19"
        self.matches = [
            dict(matchId=1, matchNumStr="周六013", matchDate=self.day,
                 homeTeamAbbName="曼城", awayTeamAbbName="赫尔城", hhad={"goalLine": "-2"}),
            dict(matchId=2, matchNumStr="周六016", matchDate="2026-12-20",
                 homeTeamAbbName="利物浦", awayTeamAbbName="热刺", hhad={"goalLine": "-1"}),
        ]
        self.jc = {"value": {"matchInfoList": [
            {"businessDate": self.day, "subMatchList": self.matches},
            {"businessDate": "2026-12-26", "subMatchList": [dict(self.matches[0], matchId=3)]},
        ]}}
        self.scores = {m["matchNumStr"]: dict(matchId=str(m["matchId"]), score="2:1",
                                            sources=["ESPN", "LiveScore"], status="FT")
                       for m in self.matches}

    def test_integer_line_only(self):
        for value in (None, "", False, True, 0, "-0.00", -1.25, "0.5", "1.0001", "nan", "平手"):
            with self.subTest(value=value):
                self.assertIsNone(goal_line(value))
                with self.assertRaises(ValueError):
                    judge("hhad", "h", value, 1, 0)
        for value in ("+2", "2.00", 2.0, 2):
            self.assertEqual(classify_hhad(value, 1, 2), ("让胜", "下盘", "小负赢盘"))
        self.assertTrue(judge("hhad", "d", "+2", 0, 2))
        self.assertTrue(judge("hhad", "a", "-2", 2, 1))

    def test_no_default_line_for_ticket(self):
        scores = parse_scores(self.scores)
        leg = {"match": "周六013", "pool": "hhad", "picks": {"a": 2}}
        ticket = {"name": "测试", "legs": [leg]}
        self.assertEqual(settle_ticket(ticket, scores)["status"], "未确认")
        leg["goalLine"] = "-1.5"
        self.assertEqual(settle_ticket(ticket, scores)["status"], "未确认")
        leg["goalLine"] = "-2"
        self.assertEqual(settle_ticket(ticket, scores)["status"], "中")
        leg.update(pool="had", picks={"h": 2})
        del leg["goalLine"]
        self.assertEqual(settle_ticket(ticket, scores)["status"], "中")

    def test_after_midnight_and_handicap_draw_in_denominator(self):
        report = summarize(self.jc, self.scores, self.day)
        self.assertEqual(report["分类"], {"下盘": 1, "上盘": 1})
        self.assertEqual(report["下盘占比"], "50.0%")
        self.assertEqual(report["上盘占比"], "50.0%")
        self.assertEqual(report["上盘构成"], {"让平": 1, "打穿": 0})
        self.assertEqual(report["逐场"][0]["受让方"], "赫尔城")
        self.assertEqual(report["逐场"][1]["归类"], "上盘")
        self.assertEqual(report["逐场"][1]["细分"], "让平")
        self.assertEqual(report["逐场"][1]["竞彩结果"], "让平")

    def test_upper_split_and_official_result_are_separate(self):
        self.matches[0]["hhad"]["goalLine"] = "+2"
        self.scores["周六013"]["score"] = "0:3"
        report = summarize(self.jc, self.scores, self.day)
        self.assertEqual(report["分类"], {"下盘": 0, "上盘": 2})
        self.assertEqual(report["上盘构成"], {"让平": 1, "打穿": 1})
        self.assertEqual(report["上盘内部占比"], {"让平": "50.0%", "打穿": "50.0%"})
        self.assertEqual(report["竞彩结果分布"], {"让胜": 0, "让平": 1, "让负": 1})
        self.assertEqual(report["逐场"][0]["让球方"], "赫尔城")
        self.assertEqual(report["逐场"][0]["细分"], "打穿")
        self.assertTrue(all(v is None for v in report["下盘内部占比"].values()))
        for gl, home, away in [(2, 0, 2), (-2, 2, 0)]:
            self.assertEqual(classify_hhad(gl, home, away), ("让平", "上盘", "让平"))
            self.assertTrue(judge("hhad", "d", gl, home, away))
            for pick in ("h", "a"):
                self.assertFalse(judge("hhad", pick, gl, home, away))

    def test_incomplete_records_excluded(self):
        for changes in [dict(sources=["ESPN", " espn "]), dict(sources=["x", ""]),
                        dict(sources="ESPN"), dict(status="LIVE"), dict(status="FT_PEN"),
                        dict(matchId=3), dict(matchId=None), dict(score="-1:0")]:
            with self.subTest(changes=changes):
                scores = dict(self.scores)
                scores["周六016"] = dict(scores["周六016"], **changes)
                report = summarize(self.jc, scores, self.day)
                self.assertEqual(report["已统计"], 1)
                self.assertEqual(report["下盘占比"], "100.0%")
                self.assertIn("周六016", report["待核"])
        self.matches[0].update(hhad={}, yazhi={"line": 1.5})
        del self.scores["周六016"]
        report = summarize(self.jc, self.scores, self.day)
        self.assertEqual(report["已统计"], 0)
        self.assertEqual(len(report["待核"]), 2)
        self.assertIsNone(report["下盘占比"])
        self.assertIsNone(report["上盘占比"])
        self.assertTrue(all(v is None for v in report["上盘内部占比"].values()))

    def test_duplicate_or_wrong_day(self):
        with self.assertRaises(ValueError):
            summarize(self.jc, self.scores, "2026-12-12")
        self.matches.append(self.matches[0].copy())
        with self.assertRaises(ValueError):
            summarize(self.jc, self.scores, self.day)
