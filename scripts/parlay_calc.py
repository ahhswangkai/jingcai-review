#!/usr/bin/env python3
"""过关票回报计算（固化版 v1，2026-12-14）

背景：12-13 一天里过关票的回报和概率重算了四次，每次都在临时目录重写脚本，
其中两次算出错（期望没减总投入、让球三格定义写反），空表和假正期望都被当成
结果输出过。这里把口径固定下来，以后直接调用，不再临时重写。

用法：
  python3 parlay_calc.py                       # 跑回归自测
  python3 parlay_calc.py ticket.json prob.json # 算一张票，见下方格式

票单格式（与 settle.py 的 build_ticket 一致，外加过关方式）：
  [{"name": "2关+3关 3倍", "stake_per_bet": 2, "multiplier": 3,
    "parlay": [2, 3],
    "legs": [{"match": "周日006", "pool": "had", "picks": {"d": 4.95}},
             {"match": "周日008", "pool": "had", "picks": {"d": 3.95}}]}]
  每场只取一个选项时，picks 里只放一项；同场多选项按复式处理。

概率文件格式（每场每个选项的命中概率，两个口径各给一份；没有的口径可不写）：
  {"p_ratio": {"周日006|had|d": 0.20, ...},
   "p_pois":  {"周日006|had|d": 0.19, ...}}
  同一场里各选项的概率必须彼此独立于其它场次；同场多选项按互斥处理
  （同场多选时不允许两个选项同时成立，按"恰中其中之一"枚举）。

口径（与台账一致）：
  - 注数 = 各过关方式的组合数之和；投入 = 注数 × 每注金额 × 倍数
  - 回报 = 命中的注 × 每注金额 × 倍数 × 各腿赔率乘积
  - 期望 = Σ(各结果组合的概率 × 该组合的回报) ÷ 投入 − 1
  - "回本及以上" = 回报 ≥ 投入 的概率；"净赚" = 回报 > 投入 的概率
"""
import json
import sys
from itertools import combinations, product


def expand_legs(legs):
    """每场展开成 (match, pool, pick, odds) 列表，同场多选项按互斥处理。"""
    out = []
    for leg in legs:
        picks = leg["picks"]
        out.append([(leg["match"], leg["pool"], k, float(v)) for k, v in picks.items()])
    return out


def calc(ticket, probs):
    """算一张过关票在各概率口径下的回报分布与期望。"""
    legs = expand_legs(ticket["legs"])
    parlay = ticket.get("parlay") or [len(legs)]
    mult = ticket.get("multiplier", 1)
    per = ticket["stake_per_bet"]
    bets = [c for k in parlay for c in combinations(range(len(legs)), k)]
    stake = len(bets) * per * mult

    def odds_of(sel):
        p = 1.0
        for item in sel:
            p *= item[3]
        return p

    result = {"name": ticket.get("name", ""), "bets": len(bets), "stake": stake, "by": {}}
    for key, table in probs.items():
        ev = 0.0
        rows = {}
        p_zero = p_be = p_win = 0.0
        maxpay = 0.0
        # 同场多选项互斥：每个场次只选一个选项，各场之间相互独立
        # 每场除所列选项外，再补一个"都没打出"的结果，概率为该场所列选项概率之余
        for choice in product(*[leg + [None] for leg in legs]):
            pr = 1.0
            for leg, item in zip(legs, choice):
                if item is None:
                    q = 1.0 - sum(table[f"{m}|{pool}|{pick}"] for m, pool, pick, _ in leg)
                    if q < -1e-9:
                        raise ValueError(f"{key}: {leg[0][0]} 所列选项概率合计超过 1")
                    q = max(q, 0.0)
                else:
                    q = table.get(f"{item[0]}|{item[1]}|{item[2]}")
                pr *= q
            hit = {(i, item[2]) for i, item in enumerate(choice) if item is not None}
            pay = 0.0
            for b in bets:
                if all(choice[i] is not None for i in b):
                    pay += per * mult * odds_of([choice[i] for i in b])

            k = len({i for i, _ in hit})
            r = rows.setdefault(k, [0.0, float("inf"), 0.0])
            r[0] += pr
            r[1] = min(r[1], pay)
            r[2] = max(r[2], pay)
            ev += pr * pay
            maxpay = max(maxpay, pay)
            if pay == 0:
                p_zero += pr
            if pay >= stake:
                p_be += pr
            if pay > stake:
                p_win += pr
        total = sum(v[0] for v in rows.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"{key}: 概率合计 {total:.6f}，不等于 1，检查概率文件")
        result["by"][key] = {
            "ev": ev / stake - 1, "ev_amount": ev - stake,
            "p_zero": p_zero, "p_be": p_be, "p_win": p_win, "maxpay": maxpay,
            "rows": {k: {"p": v[0], "lo": v[1], "hi": v[2]} for k, v in sorted(rows.items())},
        }
    return result


def show(result):
    keys = list(result["by"])
    print(f"{result['name']}: {result['bets']} 注，投入 {result['stake']:.0f} 元")
    for k in keys:
        r = result["by"][k]
        print(f"  [{k}] 期望 {r['ev']*100:+.1f}%（{r['ev_amount']:+.1f} 元） 最高 {r['maxpay']:.2f} 元 "
              f"一分不回 {r['p_zero']*100:.1f}% 回本及以上 {r['p_be']*100:.1f}% 净赚 {r['p_win']*100:.1f}%")
        for n, v in r["rows"].items():
            if v["p"] > 0:
                print(f"      恰中 {n} 场: {v['p']*100:5.1f}%  回报 {v['lo']:.1f} ~ {v['hi']:.1f} 元")


def selftest():
    # 回归 1：12-13 用户截图方案一（3 关 + 4 关，5 倍，15 注 150 元）。
    # 当时逐项手算的最高奖金是 20709.74 元（页面显示 20709.76）。
    sel = [("周日006", 4.95), ("周日007", 3.80), ("周日008", 3.95), ("周日015", 3.65), ("周日016", 4.15)]
    t = {"name": "方案一", "stake_per_bet": 2, "multiplier": 5, "parlay": [3, 4],
         "legs": [{"match": m, "pool": "had", "picks": {"d": o}} for m, o in sel]}
    p = {"p": {f"{m}|had|d": 0.2 for m, _ in sel}}
    r = calc(t, p)["by"]["p"]
    assert abs(r["maxpay"] - 20709.74) < 30, r["maxpay"]
    assert r["maxpay"] > 20700
    # 回归 3：18 注 36 元的比分票（2×3×3）
    t3 = {"name": "比分票", "stake_per_bet": 2, "parlay": [3],
          "legs": [{"match": "周六008", "pool": "crs", "picks": {"4:1": 14.0, "4:2": 22.0}},
                   {"match": "周六015", "pool": "crs", "picks": {"2:2": 10.5, "3:2": 14.0, "3:3": 28.0}},
                   {"match": "周六016", "pool": "crs", "picks": {"2:2": 9.0, "2:3": 13.5, "3:3": 23.0}}]}
    p3 = {"p": {f"{l['match']}|crs|{k}": 0.02 for l in t3["legs"] for k in l["picks"]}}
    r3 = calc(t3, p3)["by"]["p"]
    assert abs(r3["maxpay"] - 22 * 28 * 23 * 2) < 0.01, r3["maxpay"]
    # 注数与投入
    r1 = calc(t, p)
    assert r1["bets"] == 15 and r1["stake"] == 150, (r1["bets"], r1["stake"])
    print("parlay_calc 自测通过：方案一最高 %.2f 元、比分票最高 %.0f 元" % (r["maxpay"], r3["maxpay"]))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        show(calc(json.load(open(sys.argv[1]))[0], json.load(open(sys.argv[2]))))
    else:
        selftest()
