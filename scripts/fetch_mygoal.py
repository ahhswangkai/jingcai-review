#!/usr/bin/env python3
"""mygoal.top 竞彩接口（2026-12-09 接入；用户规定：本站只用来取竞彩官方数据，市场数据一律取澳客、足彩网、betexplorer）
来源：
  GET https://mygoal.top/api/calc/matches        竞彩官方计算器镜像（胜平负/让球/总进球/比分/半全场），由 fetch_jc.py 负责落盘
  GET https://mygoal.top/api/matches             竞彩官方计算器的各选项支持率（体彩计算器数据，带抓取时间）
用法：
  python3 fetch_mygoal.py [out.json]             # 当日在售各场的竞彩赔率与支持率；默认存 /tmp/mygoal_support.json
口径：
  - 支持率是竞彩官方计算器页面公开的投注比例，整数百分比，带抓取时间；只有胜平负和让球两项有
  - 支持率属于资金流向：按 SKILL 第 52、53 条，只用于提醒不要跟买热门，不单独决定一个格是否成立
  - 本站另带的亚盘、大小球、历史赛果字段一律不取（见第 53 条）
"""
import json, os, sys, urllib.request

BASE = "https://mygoal.top"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
KEYS = ("home_support_rate", "draw_support_rate", "away_support_rate")


def get(path, timeout=25):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA, "Accept": "application/json", "Referer": BASE + "/calculator"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read().decode())
    if not body.get("success"):
        raise RuntimeError(f"接口返回失败：{str(body)[:160]}")
    return body


def f(x):
    return "-" if x in (None, "") else f"{float(x):.2f}"


def support(d):
    """支持率 主/平/客；三项缺任何一项就不显示（不拿残缺数据凑数）"""
    if d and all(d.get(k) is not None for k in KEYS):
        return "/".join(str(int(d[k])) for k in KEYS)
    return "-"


def show(out=None):
    rows = get("/api/matches")["data"]
    if not rows:
        raise RuntimeError("接口返回 0 场")
    day = rows[0]["owner_date"]
    out = out or "/tmp/mygoal_support.json"
    keep = ("match_number", "match_time", "league", "home_team", "away_team", "status_text",
            "euro_current_win", "euro_current_draw", "euro_current_lose", "hi_handicap_value",
            "hi_current_home_odds", "hi_current_draw_odds", "hi_current_away_odds", "betting_ratio")
    json.dump({"source": "mygoal.top/api/matches（仅竞彩官方数据）", "owner_date": day,
               "data": [{k: m.get(k) for k in keep} for m in rows]}, open(out, "w"), ensure_ascii=False)
    print(f"销售日 {day}，共 {len(rows)} 场（已存 {out}）")
    for m in rows:
        br = m.get("betting_ratio") or {}
        at = (br.get("fetched_at") or "")[11:16]
        print(f"\n{m['match_number']} {m['match_time']} {m['league']} {m['home_team']} v {m['away_team']}  {m['status_text']}")
        print(f"   胜平负 {f(m.get('euro_current_win'))}/{f(m.get('euro_current_draw'))}/{f(m.get('euro_current_lose'))}"
              f"   支持率 主/平/客 {support(br.get('ordinary'))}" + (f"（{at} 取）" if at else ""))
        print(f"   让球({m.get('hi_handicap_value') or '-'}) {f(m.get('hi_current_home_odds'))}/{f(m.get('hi_current_draw_odds'))}/{f(m.get('hi_current_away_odds'))}"
              f"   支持率 主/平/客 {support(br.get('handicap'))}")


def main():
    a = sys.argv[1:]
    try:
        show(a[0] if a else None)
    except Exception as e:
        raise SystemExit(f"[失败] {str(e)[:200]}")


if __name__ == "__main__":
    main()
