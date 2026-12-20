"""2026-12-19 周六 001 至 019 的竞彩整数让球回归。"""
import unittest
from collections import Counter

from scripts.settle import classify_hhad


# 依编号排列，依次为主队让球数、主客进球、竞彩结果、上下盘、盘路细分。
MATCHES = [
    (+1, 0, 0, "让胜", "下盘", "原始平局"),
    (+1, 1, 1, "让胜", "下盘", "原始平局"),
    (-1, 2, 1, "让平", "上盘", "让平"),
    (+1, 4, 0, "让胜", "下盘", "受让方直接赢球"),
    (+1, 0, 0, "让胜", "下盘", "原始平局"),
    (-1, 1, 4, "让负", "下盘", "受让方直接赢球"),
    (+1, 0, 2, "让负", "上盘", "打穿"),
    (-1, 4, 0, "让胜", "上盘", "打穿"),
    (-1, 2, 2, "让负", "下盘", "原始平局"),
    (-1, 1, 1, "让负", "下盘", "原始平局"),
    (-1, 1, 1, "让负", "下盘", "原始平局"),
    (-1, 3, 0, "让胜", "上盘", "打穿"),
    (-2, 2, 1, "让负", "下盘", "小负赢盘"),
    (+1, 1, 3, "让负", "上盘", "打穿"),
    (+1, 1, 1, "让胜", "下盘", "原始平局"),
    (-1, 2, 1, "让平", "上盘", "让平"),
    (-1, 2, 0, "让胜", "上盘", "打穿"),
    (+1, 1, 3, "让负", "上盘", "打穿"),
    (-1, 0, 3, "让负", "下盘", "受让方直接赢球"),
]


class HandicapReplayTest(unittest.TestCase):
    def test_saturday_results_and_totals(self):
        results = []
        for i, (gl, h, a, outcome, side, reason) in enumerate(MATCHES, 1):
            with self.subTest(match=f"周六{i:03d}"):
                result = classify_hhad(gl, h, a)
                self.assertEqual(result, (outcome, side, reason))
                results.append(result)
        self.assertEqual(len(results), 19)
        outcomes, sides, reasons = zip(*results)
        self.assertEqual(Counter(outcomes), {"让胜": 8, "让平": 2, "让负": 9})
        self.assertEqual(Counter(sides), {"下盘": 11, "上盘": 8})
        self.assertEqual(Counter(reasons), {
            "原始平局": 7, "受让方直接赢球": 3, "小负赢盘": 1,
            "让平": 2, "打穿": 6,
        })

    def test_swapping_home_and_away_preserves_side_and_reason(self):
        opposite = {"让胜": "让负", "让负": "让胜", "让平": "让平"}
        for i, (gl, h, a, outcome, side, reason) in enumerate(MATCHES, 1):
            with self.subTest(match=f"周六{i:03d}"):
                self.assertEqual(classify_hhad(-gl, a, h), (opposite[outcome], side, reason))
