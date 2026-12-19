#!/usr/bin/env python3
"""定稿前核对比分的共同前提、两次快照和第 70 条平局门槛。只读。"""
import argparse
import json
import re
from datetime import datetime
from pathlib import Path

if __package__:
    from .draw_scan import build, line_change, number
else:
    from draw_scan import build, line_change, number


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
    for team, a, b in zip(("主队", "客队"), first, second):
        if a == b == 0:
            checks.append(f"两组都假设{team}不进球，复核{team}破门的情形")
        elif a == b:
            checks.append(f"两组都假设{team}恰进{a}球，复核{team}进{a+1}球的情形")
        if min(a, b) > 0:
            checks.append(f"两组都漏掉{team}被零封")
    if first[0] == first[1] and second[0] == second[1]:
        checks.append("两组都依赖平局")
    elif first[0] >= first[1] and second[0] >= second[1]:
        checks.append("都依赖主队不败")
    elif first[0] <= first[1] and second[0] <= second[1]:
        checks.append("都依赖客队不败")
    return checks


def same_match(game, prior):
    if not prior:
        return False
    if game.get("fid") and prior.get("fid") and str(game["fid"]) != str(prior["fid"]):
        return False
    return all(game.get(k) and game[k] == prior.get(k) for k in ("home", "away", "time"))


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


def market_checks(game, prior=None):
    line = number((game.get("yazhi") or {}).get("line"))
    opening = number(game.get("first_ah_line"))
    odds = [number(x) for x in (game.get("first_1x2") or [])]
    if len(odds) != 3:
        odds = [None] * 3
    lines = [f"初盘{handicap(opening)} 胜平负{'/'.join(map(show, odds))}",
             f"本次{snapshot(game)}（较初盘{line_change(opening, line)}）"]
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


def check_draft(num, draft, row):
    if not isinstance(draft, list) or len(draft) != 3 or draft[0] not in ("主胜", "平", "客胜", "待定"):
        raise ValueError(f'{num} 请用 ["主胜/平/客胜/待定", "首选比分", "备选比分"]')
    direction, a, b = draft
    first, second = parse_score(a), parse_score(b)
    notes = score_checks(first, second)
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
    if direction == "平" and not (row and row["candidate"]):
        print("  撤下首选平局，证据不足时标为待定")
        return False
    return True


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def check_order(current, previous):
    if previous.get("source") != current.get("source"):
        raise ValueError("两次快照的市场来源不一致")
    now, then = current.get("fetched_at"), previous.get("fetched_at")
    if now and then:
        if datetime.fromisoformat(then) >= datetime.fromisoformat(now):
            raise ValueError("上次快照须早于本次")
        print(f"快照 {then} → {now}")
    else:
        print("旧快照缺取数时间，按传入顺序对照，请核对时间")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("market", type=Path)
    parser.add_argument("jc", type=Path)
    parser.add_argument("day", help="销售日，如周五")
    parser.add_argument("draft", type=Path, help='如 {"周五006":["主胜","2:1","3:1"]}')
    parser.add_argument("--previous", type=Path, help="同源上次市场快照")
    args = parser.parse_args()
    try:
        market, jc, draft = map(load, (args.market, args.jc, args.draft))
        if not isinstance(draft, dict) or not draft:
            raise ValueError("请至少给出一场的方向和两组比分")
        previous = load(args.previous) if args.previous else {}
        if args.previous:
            check_order(market, previous)
        games = market["games"]
        rows = {r["num"]: r for r in build(games, jc, args.day)}
        passed = [num for num in draft if rows.get(num, {}).get("candidate")]
        print("稿内五步全过的平局候选 " + ("、".join(passed) or "无"))
        ok = True
        for num, pick in draft.items():
            if not num.startswith(args.day):
                raise ValueError(f"{num} 与销售日 {args.day} 不符")
            game = games.get(num)
            if game:
                print(f"\n{num} {game['home']} vs {game['away']}")
                for line in market_checks(game, previous.get("games", {}).get(num)):
                    print("  " + line)
            else:
                print(f"\n{num} 缺市场数据，需核实对阵")
            if not check_draft(num, pick, rows.get(num)):
                ok = False
        print("\n共同前提须逐一说明或重选备选。快照只显示区间变化，最后一次调价另查同公司历史。")
        return 0 if ok else 1
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    raise SystemExit(main())
