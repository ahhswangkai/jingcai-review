#!/usr/bin/env python3
"""按竞彩销售日统计整数让球的上下盘。上盘分让平、打穿，比分文件格式见规则 89。"""
import argparse
import json
from collections import Counter
from pathlib import Path

if __package__:
    from .settle import classify_hhad, goal_line, parse_scores
else:
    from settle import classify_hhad, goal_line, parse_scores


def summarize(jc, scores, day):
    groups = [g for g in jc["value"]["matchInfoList"] if g.get("businessDate") == day]
    if len(groups) != 1 or not groups[0].get("subMatchList"):
        raise ValueError("请核对销售日，需唯一且非空的竞彩场次表")
    if not isinstance(scores, dict):
        raise ValueError("请提供按竞彩编号索引、已核对主客和终场的比分")
    group = groups[0]
    matches = group["subMatchList"]
    if int(group.get("matchCount", len(matches))) != len(matches):
        raise ValueError("销售日场次表不完整")
    parsed = parse_scores(scores)
    rows, pending = [], {}
    counts, causes, outcomes = Counter(), Counter(), Counter()
    seen, ids = set(), set()
    for match in matches:
        num = match["matchNumStr"]
        mid = str(match.get("matchId") or "")
        if num in seen or (mid and mid in ids):
            raise ValueError(f"{num} 竞彩编号或比赛 ID 重复")
        seen.add(num)
        ids.add(mid)
        line = goal_line((match.get("hhad") or {}).get("goalLine"))
        score = parsed.get(num)
        if line is None:
            pending[num] = "竞彩让球数缺失或无效"
        elif not score or not score[2]:
            pending[num] = "缺有效比分、终场状态或双源确认"
        elif not mid or mid != str(scores[num].get("matchId")):
            pending[num] = "竞彩比赛 ID 缺失或不符"
        else:
            h, a = score[:2]
            outcome, side, cause = classify_hhad(line, h, a)
            counts[side] += 1
            causes[cause] += 1
            outcomes[outcome] += 1
            home, away = match["homeTeamAbbName"], match["awayTeamAbbName"]
            rows.append({"编号": num, "主队": home, "客队": away, "比分": f"{h}:{a}",
                         "主队让球": f"{line:+d}", "让球方": away if line > 0 else home,
                         "受让方": home if line > 0 else away, "竞彩结果": outcome,
                         "归类": side, "细分": cause})

    upper = {c: causes[c] for c in ("让平", "打穿")}
    lower = {c: causes[c] for c in ("受让方直接赢球", "原始平局", "小负赢盘")}
    def share(n, total):
        return f"{n/total:.1%}" if total else None

    return {"销售日": day, "总场次": len(matches), "已统计": len(rows), "待核": pending,
            "分类": {s: counts[s] for s in ("下盘", "上盘")},
            "下盘占比": share(counts["下盘"], len(rows)),
            "上盘占比": share(counts["上盘"], len(rows)),
            "上盘构成": upper,
            "上盘内部占比": {c: share(v, counts["上盘"]) for c, v in upper.items()},
            "下盘构成": lower,
            "下盘内部占比": {c: share(v, counts["下盘"]) for c, v in lower.items()},
            "竞彩结果分布": {c: outcomes[c] for c in ("让胜", "让平", "让负")},
            "逐场": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("day", help="销售日，例如 2026-12-19")
    parser.add_argument("jc", type=Path, help="fetch_jc.py 保存的当日竞彩场次表")
    parser.add_argument("scores", type=Path, help="带 matchId、score、status、sources 的比分文件")
    args = parser.parse_args()
    try:
        jc, scores = (json.loads(f.read_text(encoding="utf-8")) for f in (args.jc, args.scores))
        report = summarize(jc, scores, args.day)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
