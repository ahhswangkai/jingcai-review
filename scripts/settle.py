#!/usr/bin/env python3
"""竞彩票据结算器（固化版 v1，2026-12-07）
用法：
  1) 把终场比分填入 SCORES（每场必须两个独立来源 + FT 状态，否则拒绝正式结算）
  2) python3 settle.py            # 结算内置示例票
  3) python3 settle.py my.json    # 结算自定义票单（格式见 build_ticket）

票单格式（json 列表）：
  {"name": "主票", "stake_per_bet": 2,
   "legs": [{"match": "周日009", "pool": "hhad", "picks": {"h": 2.56}},
            {"match": "周日022", "pool": "hhad", "picks": {"a": 2.75}}]}
  picks = 选项->竞彩赔率；多选项即复式（每组合2元）

双源纪律（2026-12-07 马竞5:4中间比分事故后立的规矩）：
  - sources < 2 或 status != FT 的场次一律标 [未确认]，不出正式结算
  - 波胆类玩法（ttg/crs）对分钟级数据极敏感，禁止用直播中间比分结算
"""
import json, sys
from itertools import product

# ===== 当天终场比分（手工填写区）=====
# 每场: "主:客", sources 至少2个独立来源, status 必须 "FT"
SCORES = {
    "周四001": {"score": "1:1", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四002": {"score": "2:2", "sources": ["竞彩官网赛果页", "懂球帝战报"], "status": "FT"},
    "周四003": {"score": "1:4", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四004": {"score": "1:0", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四005": {"score": "2:1", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四006": {"score": "3:0", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四007": {"score": "2:2", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四008": {"score": "4:0", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四009": {"score": "2:3", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
    "周四010": {"score": "2:0", "sources": ["竞彩官网赛果页", "网易/北青报"], "status": "FT"},
}

def parse_scores(scores):
    out = {}
    for k, v in scores.items():
        try:
            h, a = map(int, v["score"].split(":"))
        except Exception:
            out[k] = None; continue
        ok = v.get("status") == "FT" and len(set(v.get("sources", []))) >= 2
        out[k] = (h, a, ok)
    return out

def judge(pool, pick, gl, h, a):
    """单选项命中判定。gl=让球线（加到主队）"""
    if pool == "had":
        m = h - a
        return {"h": m > 0, "d": m == 0, "a": m < 0}[pick]
    if pool == "hhad":
        m = (h + gl) - a
        return {"h": m > 0, "d": m == 0, "a": m < 0}[pick]
    if pool == "ttg":
        t = h + a
        return pick == f"s{min(t, 7)}"
    if pool == "crs":
        if pick in ("s1sh", "s1sd", "s1sa"):
            m = h - a
            base = {"s1sh": m > 0, "s1sd": m == 0, "s1sa": m < 0}[pick]
            listed = 0 <= h <= 5 and 0 <= a <= 5
            return base and not listed
        i, j = int(pick[1:3]), int(pick[4:6])
        return (h, a) == (i, j)
    raise ValueError(pool)

def settle_ticket(t, scores):
    per = t.get("stake_per_bet", 2)
    legs = t["legs"]
    combos = []
    unconfirmed = []
    for leg in legs:
        sc = scores.get(leg["match"])
        if sc is None or not sc[2]:
            unconfirmed.append(leg["match"])
        h, a = (sc[0], sc[1]) if sc else (None, None)
        gl = leg.get("goalLine", -1)
        hits = []
        for pick, odd in leg["picks"].items():
            if sc and sc[2] and judge(leg["pool"], pick, gl, h, a):
                hits.append((pick, odd))
        combos.append(hits)
    if unconfirmed:
        return {"name": t["name"], "status": "未确认", "matches": unconfirmed}
    if any(len(c) == 0 for c in combos):
        return {"name": t["name"], "status": "未中", "return": 0.0}
    total = 0.0
    for combo in product(*combos):
        odd = 1.0
        for _, o in combo:
            odd *= o
        total += per * odd
    return {"name": t["name"], "status": "中", "return": round(total, 2)}

def main():
    scores = parse_scores(SCORES)
    tickets = json.load(open(sys.argv[1])) if len(sys.argv) > 1 else [
        {"name": "主票 009+1×022+1", "stake_per_bet": 2, "legs": [
            {"match": "周日009", "pool": "hhad", "goalLine": 1, "picks": {"h": 2.56}},
            {"match": "周日022", "pool": "hhad", "goalLine": -1, "picks": {"a": 2.75}}]},
    ]
    for t in tickets:
        r = settle_ticket(t, scores)
        print(json.dumps(r, ensure_ascii=False))

if __name__ == "__main__":
    main()
