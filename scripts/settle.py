#!/usr/bin/env python3
"""竞彩票据结算器（固化版 v1，2026-12-07）
用法：
  1) 把终场比分填入 SCORES（每场必须两个独立来源 + FT 状态，否则拒绝正式结算）
  2) python3 settle.py            # 结算内置示例票
  3) python3 settle.py my.json    # 结算自定义票单（格式见 build_ticket）

票单格式（json 列表）：
  {"name": "主票", "stake_per_bet": 2,
   "legs": [{"match": "周日009", "pool": "hhad", "goalLine": 1, "picks": {"h": 2.56}},
            {"match": "周日022", "pool": "hhad", "goalLine": -1, "picks": {"a": 2.75}}]}
  picks = 选项->竞彩赔率；多选项即复式（每组合2元）
  hhad 必填竞彩 hhad.goalLine，正数为主队受让。整日统计用 hhad_day.py。

双源纪律（2026-12-07 马竞5:4中间比分事故后立的规矩）：
  - sources < 2 或 status != FT 的场次一律标 [未确认]，不出正式结算
  - 波胆类玩法（ttg/crs）对分钟级数据极敏感，禁止用直播中间比分结算
"""
import json, re, sys
from itertools import product

# ===== 当天终场比分（手工填写区）=====
# 每场: "主:客", sources 至少2个独立来源, status 必须 "FT"
SCORES = {
    "周六001": {"score": "3:2", "sources": ["腾讯新闻战报", "懂球帝战报", "直播吧战报"], "status": "FT"},
    "周六002": {"score": "0:1", "sources": ["懂球帝战报", "腾讯新闻战报", "goal.com 赛程赛果"], "status": "FT"},
    "周六003": {"score": "1:0", "sources": ["懂球帝战报", "stadiro", "sportscore", "直播吧战报"], "status": "FT"},
    "周六004": {"score": "2:1", "sources": ["网易战报", "唯彩看球（澳超官方赛果）"], "status": "FT"},
    "周六005": {"score": "1:0", "sources": ["betexplorer 英冠赛果页", "腾讯新闻战报"], "status": "FT"},
    "周六006": {"score": "3:3", "sources": ["betexplorer 西甲赛果页", "网易战报"], "status": "FT"},
    "周六007": {"score": "0:0", "sources": ["腾讯新闻战报", "唯彩看球战报"], "status": "FT"},
    "周六008": {"score": "4:2", "sources": ["betexplorer 德甲赛果页", "腾讯新闻战报"], "status": "FT"},
    "周六009": {"score": "1:4", "sources": ["betexplorer 德甲赛果页", "网易战报"], "status": "FT"},
    "周六010": {"score": "0:3", "sources": ["betexplorer 英超赛果页", "网易战报"], "status": "FT"},
    "周六011": {"score": "0:2", "sources": ["betexplorer 英超赛果页", "网易战报"], "status": "FT"},
    "周六012": {"score": "0:0", "sources": ["betexplorer 英超赛果页", "腾讯新闻战报"], "status": "FT"},
    "周六013": {"score": "2:0", "sources": ["betexplorer 法甲赛果页", "新浪新闻战报"], "status": "FT"},
    "周六014": {"score": "0:0", "sources": ["腾讯新闻战报", "网易战报"], "status": "FT", "note": "洲际杯半决赛常规时间 0:0，竞彩按 90 分钟结算"},
    "周六015": {"score": "3:3", "sources": ["ESPN 记分板（FT）", "直播吧战报", "腾讯新闻战报"], "status": "FT"},
    "周六016": {"score": "2:2", "sources": ["betexplorer 德甲赛果页", "ESPN 记分板（FT）", "腾讯新闻战报"], "status": "FT"},
    "周六017": {"score": "3:0", "sources": ["ESPN 记分板（FT）", "腾讯新闻战报", "网易战报"], "status": "FT", "note": "荷甲第 16 轮， 三个进球都在下半场；12-13 10:20 补到第二、三处来源"},
    "周六018": {"score": "2:1", "sources": ["竞彩官网赛果页", "livescore.com 比分页（FT）"], "status": "FT", "note": "12-14 07:50 补到第二处来源"},
    "周六019": {"score": "0:4", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "吉维森特 v 里斯本竞技；12-14 07:50 补"},
    "周六020": {"score": "2:0", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "新英格兰 v 夏洛特；12-14 07:50 补"},
    # 12-13 周日销售日（12-14 07:50 结算）
    "周日001": {"score": "3:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "广岛三箭 v 鹿岛鹿角"},
    "周日003": {"score": "0:3", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "浦和红钻 v 川崎前锋"},
    "周日004": {"score": "1:6", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "西悉尼 v 惠灵顿"},
    "周日005": {"score": "2:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "拉齐奥 v 罗马"},
    "周日006": {"score": "2:2", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）", "腾讯新闻战报", "网易战报"], "status": "FT", "note": "马竞 v 瓦伦西亚；主客以竞彩场次表为准"},
    "周日007": {"score": "6:5", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "格罗宁根 v 费耶诺德"},
    "周日008": {"score": "4:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "阿森纳 v 伯恩茅斯"},
    "周日009": {"score": "2:2", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "12-13 周日：桑德兰 v 诺丁汉森林；此处覆盖了 12-06 周日 009 的旧键"},
    "周日010": {"score": "2:0", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "洛里昂 v 里尔"},
    "周日011": {"score": "1:4", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "美因茨 v 弗赖堡"},
    "周日012": {"score": "1:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）", "腾讯新闻战报"], "status": "FT", "note": "拉科鲁尼亚 v 毕尔巴鄂"},
    "周日013": {"score": "0:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "卡萨皮亚 v 马德拉国民"},
    "周日014": {"score": "0:3", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "利勒斯特伦 v 特罗姆瑟"},
    "周日015": {"score": "0:6", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "考文垂 v 阿斯顿维拉"},
    "周日016": {"score": "3:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）", "腾讯新闻战报", "懂球帝战报"], "status": "FT", "note": "霍芬海姆 v 拜仁"},
    "周日017": {"score": "1:0", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "帕尔马 v 佛罗伦萨"},
    "周日018": {"score": "2:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "水晶宫 v 曼联；12-13 周日"},
    "周日019": {"score": "1:1", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "那不勒斯 v AC米兰；12-13 周日"},
    "周日020": {"score": "1:2", "sources": ["ESPN 记分板（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "里昂 v 马赛；12-13 周日"},
    # 12-14 周一销售日（12-15 08:14 结算，UTC 日期 20261214）
    "周一001": {"score": "4:0", "sources": ["ESPN 记分板 ned.2（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "福伦丹 v 埃因霍温FC；19:55 新开售，未给方向"},
    "周一002": {"score": "1:2", "sources": ["ESPN 记分板 ita.1（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "尤文图斯 v 蒙扎；大冷，尤文主场告负"},
    "周一003": {"score": "0:0", "sources": ["ESPN 记分板 fra.2（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "索肖 v 蒙彼利埃；平"},
    "周一004": {"score": "2:0", "sources": ["ESPN 记分板 eng.1（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "赫尔城 v 热刺；大冷，赫尔城主场取胜"},
    "周一005": {"score": "1:1", "sources": ["ESPN 记分板 esp.1（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "西班牙人 v 塞尔塔；平"},
    "周一006": {"score": "3:2", "sources": ["ESPN 记分板 por.1（FT）", "livescore.com 比分页（FT）"], "status": "FT", "note": "本菲卡 v 布拉加"},
}

def parse_scores(scores):
    out = {}
    for k, v in scores.items():
        match = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", str(v.get("score"))) if isinstance(v, dict) else None
        if not match:
            out[k] = None
            continue
        h, a = map(int, match.groups())
        sources = v.get("sources")
        names = {s.strip().casefold() for s in sources if isinstance(s, str) and s.strip()} if isinstance(sources, list) else set()
        ok = v.get("status") == "FT" and len(names) >= 2
        out[k] = (h, a, ok)
    return out


def goal_line(value):
    """竞彩主队让球数。接受带符号的整数及等值小数，缺失或无效时不猜。"""
    match = re.fullmatch(r"([+-]?[0-9]+)(?:\.0+)?", str(value).strip())
    return (int(match[1]) or None) if match else None


def classify_hhad(gl, h, a):
    """返回（官方赛果、复盘归类、细分）。让平归入上盘，票据仍只按官方赛果判定。"""
    line = goal_line(gl)
    if line is None:
        raise ValueError("竞彩 hhad.goalLine 必须是非零整数")
    if not all(type(x) is int and x >= 0 for x in (h, a)):
        raise ValueError("主客进球数必须是非负整数")
    margin = h + line - a
    if margin == 0:
        return "让平", "上盘", "让平"
    result = "让胜" if margin > 0 else "让负"
    if (margin > 0) != (line > 0):
        return result, "上盘", "打穿"
    diff = h - a if line > 0 else a - h
    cause = "受让方直接赢球" if diff > 0 else "原始平局" if diff == 0 else "小负赢盘"
    return result, "下盘", cause


def judge(pool, pick, gl, h, a):
    """单选项命中判定。gl=让球线（加到主队）"""
    if pool == "had":
        m = h - a
        return {"h": m > 0, "d": m == 0, "a": m < 0}[pick]
    if pool == "hhad":
        result, _, _ = classify_hhad(gl, h, a)
        return result == {"h": "让胜", "d": "让平", "a": "让负"}[pick]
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
        gl = goal_line(leg.get("goalLine")) if leg["pool"] == "hhad" else None
        if sc is None or not sc[2] or (leg["pool"] == "hhad" and gl is None):
            unconfirmed.append(leg["match"])
            continue
        h, a = sc[:2]
        hits = []
        for pick, odd in leg["picks"].items():
            if judge(leg["pool"], pick, gl, h, a):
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
