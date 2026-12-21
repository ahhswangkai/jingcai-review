"""赛前快照和定稿检查。测试只使用赛前字段。"""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import check_preview, draw_scan
from scripts.draw_scan import outcome_split, review_points


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.old = dict(fid="42", home="主队", away="客队", time="2026-12-19 16:40", league="联赛",
                        yazhi=dict(line=.5, hw=.95, aw=.91), ouzhi=dict(h=1.95, a=3.55))
        self.now = dict(self.old, first_1x2=[1.8, 3.9, 3.8], first_ah_line=.5,
                        yazhi=dict(line=.5, hw=1.045, aw=.84),
                        ouzhi=dict(h=2.02, a=3.4, p_h=.467, p_d=.255, p_a=.278))

    def test_two_price_steps_and_underdog_water_both_directions(self):
        self.assertEqual(set(review_points(self.now, self.old)), {"冷胜"})
        self.assertIn("客队不败53.3%，其中平局25.5%、客胜27.8%", outcome_split(self.now))
        for g in [self.old, self.now]:
            odds, ah = g["ouzhi"], g["yazhi"]
            odds["h"], odds["a"] = odds["a"], odds["h"]
            ah["hw"], ah["aw"] = ah["aw"], ah["hw"]
            ah["line"] *= -1
        self.now["first_1x2"].reverse()
        self.now["first_ah_line"] *= -1
        self.now["ouzhi"].update(p_h=.278, p_a=.467)
        self.assertIn("客胜赔", review_points(self.now, self.old)["冷胜"])
        self.assertIn("主队不败53.3%", outcome_split(self.now))

    def test_no_false_trend(self):
        for change in [dict(fid="43"), dict(home="别队"), dict(time="2026-12-26 16:40"),
                       dict(ouzhi={"h": 1.8}), dict(ouzhi={"h": 2.1}), dict(ouzhi={}),
                       dict(yazhi={"line": .5, "aw": .84}), dict(yazhi={"line": .5}),
                       dict(yazhi={"line": .75, "aw": .94}), dict(yazhi=None)]:
            with self.subTest(change=change):
                self.assertNotIn("冷胜", review_points(self.now, dict(self.old, **change)))
        self.assertFalse(review_points(self.now))
        self.assertFalse(review_points(dict(self.now, first_1x2=[0, 3, 4]), self.old))
        self.assertIn("不能拆分", outcome_split(self.old))

    def test_retreat_from_open_or_previous_not_switch_or_level_water(self):
        for sign in (1, -1):
            self.now["first_ah_line"] = sign * .75
            self.now["yazhi"]["line"] = sign * .5
            self.assertIn("退盘", review_points(self.now))
            self.assertIn("受让方直接赢球", review_points(self.now)["退盘"])
            self.assertIn("同线水位", review_points(self.now)["退盘"])
            self.now["first_ah_line"] = sign * .25
            self.old["yazhi"]["line"] = sign * .75
            self.assertEqual(set(review_points(self.now, self.old)), {"退盘"})
            self.now["yazhi"]["line"] = 0
            self.assertIn("退盘", review_points(self.now))
            self.old["yazhi"]["line"] = 0
            self.assertNotIn("冷胜", review_points(self.now, self.old))
            self.now["yazhi"]["line"] = sign * -.25
            self.assertFalse(review_points(self.now))

    def test_missing_rows_are_not_reported_as_dropped(self):
        num = "周六005"
        rows = {num: {"candidate": True}}
        previous = {num: self.old}
        for game, current, earlier in [(None, rows, rows), (self.now, {}, rows), (self.now, rows, {})]:
            points = draw_scan.match_review(num, game, current, previous, earlier, True)
            self.assertIn("缺数", points)
            self.assertNotIn("落选", points)
        points = draw_scan.match_review(num, self.now, rows, {}, {}, True)
        self.assertNotIn("缺数", points)

    def test_retreat_compares_scoring_draws_and_removes_duplicates(self):
        crs = dict.fromkeys(check_preview.POOL_KEYS, 15)
        for pair in [((2, 1), (1, 2)), ((2, 0), (2, 1)), ((1, 1), (0, 0))]:
            report = check_preview.score_weights(crs, *pair, compare_draws=True)
            for n in range(4):
                self.assertEqual(report.count(f"{n}:{n} "), 1)

    def test_final_requires_specific_notes_and_cannot_waive_draw_gate(self):
        pick = ["主胜", "2:0", "2:1"]
        points = {"退盘": "查平", "冷胜": "查客胜"}
        notes = {"退盘": "分析平局", "冷胜": "核对客队反击", "进球": "保留依据和失效条件"}
        with redirect_stdout(io.StringIO()):
            for key in notes:
                for blank in ("  ", True, None):
                    record = {"周六006": dict(notes, **{key: blank})}
                    self.assertFalse(check_preview.check_draft("周六006", pick, None,
                                                              points=points, reviews=record))
            self.assertTrue(check_preview.check_draft("周六006", pick, None, points=points,
                                                     reviews={"周六006": notes}))
            self.assertFalse(check_preview.check_draft("周六006", ["平", "1:1", "0:1"], None,
                                                      reviews={"周六006": notes}))
            self.assertTrue(check_preview.check_draft("周六006", ["主胜", "2:0", "1:1"], None,
                                                     reviews={}))

    def test_same_margin_requires_its_own_review_at_final_only(self):
        num = "周一001"
        for pick, label in [
            (["主胜", "2:1", "1:0"], "主队净胜1球"),
            (["客胜", "0:2", "1:3"], "客队净胜2球"),
            (["平", "0:0", "1:1"], "平局"),
        ]:
            row = {"candidate": True}
            with self.subTest(pick=pick), redirect_stdout(io.StringIO()) as log:
                self.assertTrue(check_preview.check_draft(num, pick, row))
                self.assertIn("两组都要求" + label, log.getvalue())
                for invalid in [None, " ", True]:
                    notes = {num: {"净胜差": invalid, "进球": "已核对"}}
                    self.assertFalse(check_preview.check_draft(num, pick, row, reviews=notes))
                notes = {num: {"净胜差": "已对照小一球、大一球及共同失效条件"}}
                self.assertTrue(check_preview.check_draft(num, pick, row, reviews=notes))

    def test_margin_review_preserves_existing_checks(self):
        num = "周一001"
        pick = ["主胜", "2:1", "1:0"]
        points = {"退盘": "查双方进球和平局"}
        with redirect_stdout(io.StringIO()):
            for key in ["净胜差", "退盘"]:
                self.assertFalse(check_preview.check_draft(num, pick, None, points=points,
                                                          reviews={num: {key: "已核对"}}))
            both = {num: {"净胜差": "比较其他赛果", "退盘": "已核对双方机会"}}
            self.assertTrue(check_preview.check_draft(num, pick, None, points=points, reviews=both))
            self.assertFalse(check_preview.check_draft(num, ["平", "1:1", "2:2"], None, reviews=both))
            for other in ["1:2", "4:2"]:
                self.assertTrue(check_preview.check_draft(num, ["主胜", "2:1", other], None, reviews={}))

    def test_same_margin_shows_alternatives_without_rewriting_picks(self):
        for pair in [((2, 1), (1, 0)), ((1, 2), (0, 1)), ((1, 1), (2, 2))]:
            alt = check_preview.comparison_scores(*pair)
            diff = pair[0][0] - pair[0][1]
            self.assertTrue({diff - 1, diff + 1} <= {h - a for h, a in alt})
            self.assertTrue({(2, 1), (1, 2), (1, 1)} <= set(alt).union(pair))
            self.assertTrue(set(alt).isdisjoint(pair))
            self.assertEqual(len(alt), len(set(alt)))

    def test_previous_jc_only_used_for_previous_gates(self):
        num = "周六005"
        game = dict(self.old, first_ah_line=0, first_1x2=[2.7, 3.4, 2.7], yazhi={"line": 0},
                    daxiao={"2.5": {"n": 4, "p_over": .49}})
        match = dict(matchNumStr=num, matchDate="2026-12-19", matchTime="16:40:00",
                     had={"h": 2.5, "d": 3, "a": 2.5}, ttg={f"s{i}": 8 for i in range(8)})
        with tempfile.TemporaryDirectory() as directory:
            def save(name, data):
                path = Path(directory) / name
                path.write_text(json.dumps(data), encoding="utf-8")
                return str(path)

            def pair(time, pd, price):
                odds = dict(d=3.3, p_h=.36, p_d=pd, p_a=.64-pd)
                games = {num: dict(game, ouzhi=odds)}
                market = dict(source="test", games=games, fetched_at="2026-12-19T"+time)
                m = dict(match, crs={"s00s00": price, "s01s01": 5})
                jc = {"value": {"matchInfoList": [{"subMatchList": [m]}]}}
                return save(time+"-market", market), save(time+"-jc", jc)

            prev, prev_jc = pair("11:18", .279, 10)
            now, jc = pair("16:34", .276, 7)
            options = ["--previous", prev, "--previous-jc", prev_jc]
            draft = save("draft", {num: ["主胜", "2:1", "1:2"]})
            for module, extra in [(draw_scan, []), (check_preview, [draft, "--final", save("notes", {})])]:
                argv = ["scan", now, jc, "周六", *options, *extra]
                output = io.StringIO()
                with patch.object(sys, "argv", argv), redirect_stdout(output):
                    result = module.main()
                self.assertIn("本次未过第3步", output.getvalue())
                self.assertIn("27.9%→27.6%（-0.30个百分点）", output.getvalue())
                if module is draw_scan:
                    self.assertIn("无平局结构候选", output.getvalue())
                else:
                    self.assertEqual(result, 1)
                    self.assertIn("定稿缺复核记录 落选", output.getvalue())


if __name__ == "__main__":
    unittest.main()
