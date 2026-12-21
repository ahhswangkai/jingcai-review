#!/usr/bin/env python3
"""检查方向与两组比分。用 --final 复核.json 在定稿时检查各项复核记录。只读。"""
import argparse
import re
from pathlib import Path

if __package__:
    from .draw_scan import (add_snapshot_args, build, check_order, line_change, load, number,
                            match_review, outcome_split, previous_snapshot, same_match)
else:
    from draw_scan import (add_snapshot_args, build, check_order, line_change, load, number,
                           match_review, outcome_split, previous_snapshot, same_match)


def parse_score(text):
    match = re.fullmatch(r"\s*(\d+)\s*[:：-]\s*(\d+)\s*", str(text))
    if not match:
        raise ValueError(f"比分格式有误 {text!r}")
    return tuple(map(int, match.groups()))


def score_checks(first, second):
    """提示需要检验的假设，允许有依据地保留共同前提。"""
    if first == second:
        raise ValueError("首选和备选比分重复")
    checks = []
    if (0, 0) in (first, second):
        checks.append("0:0 须结合大小球分别解释两队为何都难破门，复核 1:0、0:1 和 1:1")
    for team, a, b in zip(("主队", "客队"), first, second):
        if a == b == 0:
            checks.append(f"两组都假设{team}不进球，复核{team}破门的情形")
        elif a == b:
            checks.append(f"两组都假设{team}恰进{a}球，复核少进一球和多进一球的情形")
        if min(a, b) > 0:
            checks.append(f"两组都漏掉{team}被零封")
    if first[0] == first[1] and second[0] == second[1]:
        checks.append("两组都依赖平局")
    elif first[0] >= first[1] and second[0] >= second[1]:
        checks.append("都依赖主队不败")
    elif first[0] <= first[1] and second[0] <= second[1]:
        checks.append("都依赖客队不败")
    return checks


# 28 个单独比分加胜、平、负其他。官方返回的更新时间和变动标记不计入分母。
SCORE_KEYS = {(i, j): f"s{i:02d}s{j:02d}"
              for i, max_away in enumerate((5, 5, 5, 3, 2, 2)) for j in range(max_away + 1)}
POOL_KEYS = (*SCORE_KEYS.values(), "s1sh", "s1sd", "s1sa")


def shared_margin(first, second):
    """按主队进球减客队进球比较。共同为 0 时也要复核。"""
    margin = first[0] - first[1]
    return margin if margin == second[0] - second[1] else None


def comparison_scores(first, second):
    """对照固定进球数和固定净胜差两类共同假设。"""
    scores = []
    for side in (0, 1):
        if first[side] != second[side]:
            continue
        for goals in (first[side] - 1, first[side] + 1):
            if goals >= 0:
                for h, a in (first, second):
                    scores.append((goals, a) if side == 0 else (h, goals))
    if shared_margin(first, second) is not None:
        for h, a in (first, second):
            scores.extend(((h + 1, a), (h, a + 1)))
        # 单球小胜以外也检查打平与另一方取胜，不改动原比分。
        if first[0] != first[1]:
            scores.extend(((1, 1), (first[1], first[0])))
    if (0, 0) in (first, second):
        scores.extend(((1, 0), (0, 1), (1, 1)))
    return [s for s in dict.fromkeys(scores) if s not in (first, second)]


def goal_distribution(weights):
    """仅汇总可确定两队进球数的28格，分母仍含三项其他。"""
    teams = []
    for side, team in enumerate(("主队", "客队")):
        groups = [0.0] * 4
        for score, key in SCORE_KEYS.items():
            groups[min(score[side], 3)] += weights[key]
        teams.append(team + " " + "/".join(f"{v:.1%}" for v in groups))
    other = sum(weights[k] for k in ("s1sh", "s1sd", "s1sa"))
    return "单列比分按0/1/2/3+球汇总 " + "，".join(teams) + f"，三项其他共{other:.1%}未分配"


def score_weights(crs, first, second, *, compare_draws=False):
    prices = {key: number((crs or {}).get(key)) for key in POOL_KEYS}
    if any(v is None or v <= 0 for v in prices.values()):
        return "比分池缺价或无效，不计算31项权重和排名"
    inv = {k: 1 / v for k, v in prices.items()}
    total = sum(inv.values())
    weights = {k: v / total for k, v in inv.items()}

    def describe(score):
        label = f"{score[0]}:{score[1]}"
        key = SCORE_KEYS.get(score)
        if key is None:
            return f"{label}未单列"
        rank = 1 + sum(v > inv[key] for v in inv.values())
        return f"{label} {weights[key]:.1%}（第{rank}）"

    report = "比分池31项去水相对权重 " + "，".join(map(describe, (first, second)))
    compare = comparison_scores(first, second)
    if compare_draws:
        seen = {first, second, *compare}
        compare.extend((n, n) for n in range(4) if (n, n) not in seen)
    if compare:
        report += "\n  对照比分（不改稿） " + "，".join(map(describe, compare))
    return report + "\n  " + goal_distribution(weights)


def matched_scores(jc, num, game):
    """只采用编号、日期、开球分钟都匹配且唯一的报价，避免跨周重号。"""
    matches = [m for group in jc["value"]["matchInfoList"] for m in group["subMatchList"]
               if m.get("matchNumStr") == num and m.get("matchDate") and m.get("matchTime")
               and f"{m['matchDate']} {m['matchTime'][:5]}" == (game.get("time") or "")[:16]]
    return matches[0].get("crs") if len(matches) == 1 else None


def show(val):
    return f"{val:g}" if val is not None else "缺"


def handicap(val):
    if val is None:
        return "盘口缺失"
    if val == 0:
        return "平手"
    return ("主让" if val > 0 else "客让") + show(abs(val))


def prices(game):
    return [number((game.get("ouzhi") or {}).get(k)) for k in ("h", "d", "a")]


def snapshot(game):
    ah = game.get("yazhi") or {}
    water = "/".join(show(number(ah.get(k))) for k in ("hw", "aw"))
    return f"{handicap(number(ah.get('line')))} 主客水{water} 胜平负{'/'.join(map(show, prices(game)))}"


def totals_snapshot(game):
    """与 draw_scan 一致，取报价家数唯一最多的盘口。整盘和四分之一盘只报水位。"""
    dx = game.get("daxiao") or {}
    counts = {k: number((v or {}).get("n")) for k, v in dx.items()}
    most = max((n for n in counts.values() if n and n > 0), default=0)
    leaders = [k for k, n in counts.items() if most and n == most]
    if len(leaders) != 1:
        status = "主盘家数并列 " + "/".join(leaders) if leaders else "主盘缺失"
        return status, None, ()
    key = leaders[0]
    line = number(key)
    water = tuple(number(dx[key].get(k)) for k in ("over", "under"))
    label = f"{show(line)}球（{most:g}家）大/小水 " + "/".join(map(show, water))
    return label, line, water


def totals_check(game, prior=None):
    now, line, water = totals_snapshot(game)
    if not same_match(game, prior):
        return "大小球 本次" + now
    then, prev, old = totals_snapshot(prior)
    text = f"大小球 上次{then} → 本次{now}，"
    if None in (line, prev):
        return text + "变动未知"
    if line != prev:
        return text + ("升盘" if line > prev else "降盘") + "，不比较水位差"
    return text + "同盘" + "，".join(
        name + ("缺价" if None in (a, b) else f"{b-a:+.3f}")
        for name, a, b in zip(("大水", "小水"), old, water))


def market_checks(game, prior=None):
    line = number((game.get("yazhi") or {}).get("line"))
    opening = number(game.get("first_ah_line"))
    odds = [number(x) for x in (game.get("first_1x2") or [])]
    if len(odds) != 3:
        odds = [None] * 3
    lines = [f"初盘{handicap(opening)} 胜平负{'/'.join(map(show, odds))}",
             f"本次{snapshot(game)}（较初盘{line_change(opening, line)}）",
             totals_check(game, prior)]
    if not same_match(game, prior):
        lines.append("场次信息不匹配，略过上次快照" if prior else "缺上次快照，最近变化未知")
        return lines
    lines.insert(1, f"上次{snapshot(prior)}")
    last = line_change((prior.get("yazhi") or {}).get("line"), line)
    if last == "持平":
        changes = ["同盘"]
        for key, label in (("hw", "主水"), ("aw", "客水")):
            prev, now = number(prior["yazhi"].get(key)), number(game["yazhi"].get(key))
            changes.append(label + ("缺失" if None in (prev, now) else f"{now-prev:+.3f}"))
    else:
        changes = [f"盘口{last}，不比较水位差"]
    for label, start, prev, now in zip(("主胜", "平", "客胜"), odds, prices(prior), prices(game)):
        if prev is None or now is None:
            changes.append(label + "缺价")
            continue
        delta = now - prev
        reversal = start is not None and (prev - start) * delta < 0
        changes.append(f"{label}{delta:+.3f}" + ("（与前段反向）" if reversal else ""))
    lines.append("两次快照间 " + "，".join(changes))
    return lines


def check_draft(num, draft, row, crs=None, *, points=None, reviews=None):
    if not isinstance(draft, list) or len(draft) != 3 or draft[0] not in ("主胜", "平", "客胜", "待定"):
        raise ValueError(f'{num} 请用 ["主胜/平/客胜/待定", "首选比分", "备选比分"]')
    direction, a, b = draft
    first, second = parse_score(a), parse_score(b)
    notes = score_checks(first, second)
    required = dict(points or {})
    if any(x == y for x, y in zip(first, second)):
        required["进球"] = "解释为何保留同一队的固定球数，写明一起落空的条件，或重选备选"
    margin = shared_margin(first, second)
    if margin is not None:
        label = "平局" if margin == 0 else ("主队" if margin > 0 else "客队") + f"净胜{abs(margin)}球"
        required["净胜差"] = (f"两组都要求{label}。比较净胜差增减一球及其他赛果，"
                              "说明保留依据和共同落空条件，或更换备选")
    for key, detail in required.items():
        print(f"  复查「{key}」{detail}")
    weights = score_weights(crs, first, second, compare_draws="退盘" in required or "落选" in required)
    print(f"  首选/备选总进球 {sum(first)}/{sum(second)} 球，" + weights)
    print(f"  {direction} {a}、{b}  " + "，".join(notes or ["核对两个不同的触发条件"]))
    score_direction = "平" if first[0] == first[1] else ("主胜" if first[0] > first[1] else "客胜")
    if direction not in ("待定", score_direction):
        print("  首选比分与胜平负方向不同，分开解释单格概率和方向总概率")
    if row is None:
        print("  平局资料不足，不能入选")
    elif row["candidate"]:
        print("  平局五步通过，另核定价与基本面")
    else:
        failed = "、".join(str(k) for k, (ok, _) in row["gates"].items() if not ok)
        print(f"  平局未通过第{failed}步")
    ok = True
    if reviews is not None:
        entry = reviews.get(num, {})
        if not isinstance(entry, dict):
            raise ValueError(f"{num} 复核记录须按项目填写")
        missing = [k for k in required if not isinstance(entry.get(k), str) or not entry[k].strip()]
        if missing:
            print("  定稿缺复核记录 " + "、".join(missing))
            ok = False
    if direction == "平" and not (row and row["candidate"]):
        print("  撤下首选平局，证据不足时标为待定")
        return False
    return ok


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("market", type=Path)
    parser.add_argument("jc", type=Path)
    parser.add_argument("day", help="销售日，如周五")
    parser.add_argument("draft", type=Path, help='如 {"周五006":["主胜","2:1","3:1"]}')
    add_snapshot_args(parser)
    parser.add_argument("--final", type=Path, help='按复查项填写定稿记录，如 {"周五006":{"净胜差":"保留依据和失效条件"}}')
    args = parser.parse_args()
    try:
        market, jc, draft = map(load, (args.market, args.jc, args.draft))
        if not isinstance(draft, dict) or not draft:
            raise ValueError("请至少给出一场的方向和两组比分")
        previous, old_rows = previous_snapshot(args, market)
        reviews = load(args.final) if args.final else None
        if args.final and not isinstance(reviews, dict):
            raise ValueError("定稿复核记录须按场次填写")
        games = market["games"]
        rows = {r["num"]: r for r in build(games, jc, args.day)}
        passed = [num for num in draft if rows.get(num, {}).get("candidate")]
        print("稿内五步全过的平局候选 " + ("、".join(passed) or "无"))
        ok = True
        for num, pick in draft.items():
            if not num.startswith(args.day):
                raise ValueError(f"{num} 与销售日 {args.day} 不符")
            game = games.get(num)
            points = match_review(num, game, rows, previous, old_rows, args.previous_jc)
            if game:
                prior = previous.get(num)
                print(f"\n{num} {game['home']} vs {game['away']}")
                for line in market_checks(game, prior):
                    print("  " + line)
                if points:
                    print("  " + outcome_split(game))
            else:
                print(f"\n{num} 缺市场数据，需核实对阵")
            crs = matched_scores(jc, num, game) if game else None
            if not check_draft(num, pick, rows.get(num), crs, points=points, reviews=reviews):
                ok = False
        if args.final:
            print("\n定稿检查" + ("通过" if ok else "未通过") + "。复核记录仅查是否填写，需另核依据。")
        else:
            print("\n草稿检查。定稿时加 --final 复核.json 逐项核对记录。")
        print("快照只显示区间变化，最后一次调价另查同公司历史。")
        return 0 if ok else 1
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
