"""Run from the repository root with python3 -m unittest discover -s tests."""
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scripts import draw_scan


class DrawScanTest(unittest.TestCase):
    def setUp(self):
        self.market = {
            'time': '2026-12-19 04:00', 'league': '英冠', 'home': '主', 'away': '客',
            'ouzhi': {'p_h': .36, 'p_d': .30, 'p_a': .34, 'd': 3.1},
            'first_1x2': [2.7, 3.2, 2.8],
            'first_ah_line': .5, 'yazhi': {'line': .25},
            'daxiao': {'2.25': {'n': 13, 'p_over': .49},
                       '2.5': {'n': 3, 'p_over': .52}},
        }
        self.match = {
            'matchNumStr': '周五007', 'had': {'h': 2.5, 'd': 3.0, 'a': 2.7},
            'crs': {'s00s00': 10, 's01s01': 5},
            'ttg': {f's{i}': 8 for i in range(8)},
        }
        self.mk = {'周五007': self.market}
        self.jc = {'value': {'matchInfoList': [{'subMatchList': [self.match]}]}}

    def row(self):
        return draw_scan.build(self.mk, self.jc, '周五')[0]

    def cli(self, *args):
        with tempfile.TemporaryDirectory() as temp:
            market, jc = Path(temp)/'market.json', Path(temp)/'off.json'
            market.write_text(json.dumps({'games': self.mk}), encoding='utf-8')
            jc.write_text(json.dumps(self.jc), encoding='utf-8')
            argv = ['draw_scan.py', str(market), str(jc), '周五', *args]
            output = io.StringIO()
            with patch.object(sys, 'argv', argv), redirect_stdout(output):
                draw_scan.main()
            return output.getvalue()

    def test_match_by_number_and_kickoff_minute(self):
        self.match.update(matchDate='2026-12-19', matchTime='04:00:00')
        self.assertTrue(self.row()['candidate'])
        for field, value in [('matchDate', '2026-12-26'), ('matchTime', '04:30:00')]:
            with patch.dict(self.match, {field: value}):
                self.assertEqual(draw_scan.build(self.mk, self.jc, '周五'), [])
        duplicate = dict(self.match, matchDate='2026-12-26', crs={})
        self.jc['value']['matchInfoList'][0]['subMatchList'].append(duplicate)
        self.assertTrue(self.row()['candidate'])

    def test_line_direction_both_sides(self):
        for sign in (1, -1):
            for opening, current, expected in [
                (.5, .25, '退盘'), (.25, .5, '升盘'), (.25, .25, '持平'),
                (.25, 0, '退盘'), (0, .25, '升盘'), (0, 0, '持平'),
                (.5, -.25, '换边'), (.25, -.25, '换边'),
            ]:
                with self.subTest(sign=sign, opening=opening, current=current):
                    self.market['first_ah_line'] = sign * opening
                    self.market['yazhi']['line'] = sign * current
                    row = self.row()
                    self.assertEqual(row['line_change'], expected)
                    self.assertEqual(row['gates'][5][0], expected in ('退盘', '持平'))

    def test_missing_handicap_is_not_level(self):
        for value in (None, '', '-', float('nan')):
            self.assertEqual(draw_scan.line_change(value, 0), '未知')
            self.assertEqual(draw_scan.line_change(0, value), '未知')
        self.market['yazhi'] = None
        row = self.row()
        self.assertFalse(row['gates'][1][0])
        self.assertFalse(row['gates'][5][0])
        self.market['yazhi'] = {'line': 0}
        del self.market['first_ah_line']
        row = self.row()
        self.assertTrue(row['gates'][1][0])
        self.assertFalse(row['gates'][5][0])

    def test_draw_prices_must_be_known_and_not_rise(self):
        for first in (None, [], [2.7], [2.7, None, 2.8], [2.7, 3.0, 2.8]):
            self.market['first_1x2'] = first
            self.assertFalse(self.row()['gates'][5][0])
        self.market['first_1x2'] = [2.7, 6, 2.8]
        for price, passed in ((None, False), (5.01, False), (5.0, True)):
            self.market['ouzhi']['d'] = price
            self.assertEqual(self.row()['gates'][5][0], passed)

    def test_missing_score_cells_or_incomplete_total_pool(self):
        for pool, key in [('crs', 's00s00'), ('crs', 's01s01'), ('ttg', 's0'), ('ttg', 's7')]:
            for missing in (None, '', 0, '-'):
                with self.subTest(pool=pool, key=key, missing=missing):
                    with patch.dict(self.match[pool], {key: missing}):
                        row = self.row()
                        self.assertFalse(row['gates'][3][0])
                        self.assertIn('缺失', row['gates'][3][1])
                        self.assertFalse(row['candidate'])
        del self.match['ttg']
        self.assertFalse(self.row()['gates'][3][0])

    def test_main_line_does_not_use_secondary_price(self):
        row = self.row()
        self.assertEqual(row['mainline'], '2.25')
        self.assertEqual(row['p_over_main'], .49)
        self.assertEqual(row['p_over25'], .52)
        self.assertTrue(row['candidate'])
        self.market['daxiao']['2.5']['p_over'] = .44297
        for prob in (.501299, .5, None):
            self.market['daxiao']['2.25']['p_over'] = prob
            row = self.row()
            self.assertFalse(row['gates'][4][0])
            self.assertFalse(row['candidate'])

    def test_inclusive_probability_boundary(self):
        self.market['ouzhi'].update(p_h=.40, p_d=.28, p_a=.32)
        self.assertTrue(self.row()['candidate'])
        self.market['ouzhi'].update(p_h=.40001, p_a=.31999)
        self.assertFalse(self.row()['gates'][1][0])

    def test_tied_main_lines_do_not_depend_on_input_order(self):
        self.market['daxiao']['2.5']['n'] = 13
        for _ in range(2):
            row = self.row()
            self.assertFalse(row['candidate'])
            self.assertIn('并列', row['gates'][4][1])
            self.market['daxiao'] = dict(reversed(list(self.market['daxiao'].items())))

    def test_each_gate_can_disqualify_a_match(self):
        cases = [
            (self.market['yazhi'], {'line': .5}),
            (self.market['ouzhi'], {'p_h': .38, 'p_d': .25, 'p_a': .37}),
            (self.match['crs'], {'s01s01': 9}),
            (self.market['daxiao']['2.25'], {'p_over': .5}),
            (self.market['ouzhi'], {'d': 3.3}),
        ]
        self.assertIn('全部通过', self.cli())
        for step, (data, changes) in enumerate(cases, 1):
            with self.subTest(step=step), patch.dict(data, changes):
                row = self.row()
                self.assertEqual([k for k, (ok, _) in row['gates'].items() if not ok], [step])
                self.assertFalse(row['candidate'])
                self.assertIn('无平局结构候选', self.cli())

    def test_fit_uses_only_actual_25_market(self):
        with patch.object(draw_scan, 'fit_lambda', return_value=None) as fit:
            self.cli('--fit')
            fit.assert_called_once_with(.36, .30, .34, .52)
            fit.reset_mock()
            del self.market['daxiao']['2.5']
            self.assertTrue(self.row()['candidate'])
            self.assertIn('跳过拟合', self.cli('--fit'))
            fit.assert_not_called()


if __name__ == '__main__':
    unittest.main()
