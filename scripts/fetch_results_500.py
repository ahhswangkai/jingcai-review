#!/usr/bin/env python3
"""500彩票网 赛果抓取（竞彩官方赛果接口被 403 时的备援源，2026-12-07；**2026-12-09 已停用，改用 fetch_mygoal.py results**）
用法：python3 fetch_results_500.py 2026-12-07 [关键词1 关键词2 ...]
  日期=500 的北京日期（凌晨场次归次日）；不给关键词则输出该日全部已完场
口径：只取状态为"完"的行；同时给全场与半场比分；半场/全场两个数字都来自页面
注意：按 SKILL 双源纪律，这只是其中一个来源，正式结算前需第二个独立来源确认
"""
import re, sys
from fetch_500 import curl


def results(date):
    s = curl(f"https://live.500.com/wanchang.php?e={date}")
    out = []
    for fid, gy, body in re.findall(r'<tr id="a(\d+)" gy="([^"]+)"[^>]*>(.*?)</tr>', s, flags=re.S):
        if "完" not in body:
            continue
        lg, h, a = gy.split(",")
        t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))
        # 形如：西甲 第15轮 12-07 04:00 完 [03] 马德里竞技 5 一球 6 皇家贝蒂斯 2 [04] 2 - 1
        m = re.search(r"(\d\d-\d\d \d\d:\d\d) 完 (.*)", t)
        if not m:
            continue
        seg = m.group(2)
        sc = re.search(rf"{re.escape(h)}\s*(\d+)\s*(?:\S+\s+)?(\d+)\s*{re.escape(a)}", seg)
        ht = re.search(r"(\d+)\s*-\s*(\d+)\s*(?:析|亚|$)", seg)
        out.append({"fid": fid, "league": lg, "home": h, "away": a, "time": m.group(1),
                    "ft": (int(sc.group(1)), int(sc.group(2))) if sc else None,
                    "ht": (int(ht.group(1)), int(ht.group(2))) if ht else None, "raw": seg[:80]})
    return out


def main():
    """2026-12-09 起停用：用户决定放弃 500 彩票网。赛果备援改用 python3 fetch_mygoal.py results <销售日>"""
    raise SystemExit("fetch_results_500.py 已停用（2026-12-09，放弃 500 彩票网）。赛果备援请改用：\n"
                     "  python3 fetch_mygoal.py results 2026-12-08     # 该销售日全部场次的全场与半场比分")


def _main_disabled():
    date = sys.argv[1]
    kws = sys.argv[2:]
    rows = results(date)
    print(f"{date} 已完场 {len(rows)} 场")
    for r in rows:
        if kws and not any(k in r["home"] or k in r["away"] for k in kws):
            continue
        ft = f"{r['ft'][0]}:{r['ft'][1]}" if r["ft"] else "未解析"
        ht = f"(半场{r['ht'][0]}:{r['ht'][1]})" if r["ht"] else ""
        print(f"{r['league']} {r['time']} {r['home']} {ft} {r['away']} {ht}" + ("" if r["ft"] else f"  ← {r['raw']}"))


if __name__ == "__main__":
    main()
