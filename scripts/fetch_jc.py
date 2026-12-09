#!/usr/bin/env python3
"""竞彩官方赔率抓取（固化版 v1，2026-12-07）
用法：
  python3 fetch_jc.py                 # 全部四池，输出 /tmp/jc_today.json
  python3 fetch_jc.py had,hhad       # 指定池
  python3 fetch_jc.py had,hhad out.json
池代码：had=胜平负  hhad=让球  ttg=总进球  crs=比分
口径要点：
  - 让球线必须取 hhad.goalLine（真实让球数，可能是-2/+1），不要按-1硬编码
  - 单关标志：poolCode 对应字典里的 bettingSingle
  - 平赔在 had.d，让平在 hhad.d；比分键 s{i:02d}s{j:02d}=比分i:j，s1sh/s1sd/s1sa=胜/平/负其他
"""
import json, os, sys, urllib.request

URL = "https://webapi.sporttery.cn/gateway/jc/football/getMatchCalculatorV1.qry?poolCode={pool}&channel=c"
HEADERS = {"Referer": "https://www.sporttery.cn/",
           "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"}

def fetch(pool="had,hhad,ttg,crs", timeout=25):
    url = URL.format(pool=pool)
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except Exception as e:  # 2026-12-07 起 urllib 直连常被 403，回退 curl
        import subprocess
        r = subprocess.run(["curl", "-s", "-m", str(timeout), "-H", "Referer: https://www.sporttery.cn/", "-A", HEADERS["User-Agent"], url],
                           capture_output=True)
        d = json.loads(r.stdout.decode()) if r.stdout else {}
        if not d.get("success"):
            raise RuntimeError(f"curl 回退也失败: urllib={e} curl={r.stdout[:120]!r}")
        print(f"[提示] urllib 被拒({str(e)[:40]})，已用 curl 回退")
        return d

def flat(d):
    rows = []
    for day in d.get("value", {}).get("matchInfoList", []):
        for m in day.get("subMatchList", []):
            rows.append(m)
    return rows

def main():
    pool = sys.argv[1] if len(sys.argv) > 1 else "had,hhad,ttg,crs"
    out = sys.argv[2] if len(sys.argv) > 2 else "/tmp/jc_today.json"
    d = None
    for attempt in range(3):   # 12-08 09:00 实测：接口偶发返回 0 场（非报错），直接存盘会让下游脚本读到空文件
        d = fetch(pool)
        if flat(d):
            break
        print(f"[提示] 第 {attempt + 1} 次返回 0 场，2 秒后重试")
        import time; time.sleep(2)
    rows = flat(d)
    if not rows and os.path.exists(out):
        raise RuntimeError(f"三次均返回 0 场，未覆盖已有的 {out}")
    json.dump(d, open(out, "w"), ensure_ascii=False)
    print(f"已保存 {out}，共 {len(rows)} 场")
    for m in rows:
        had, hh = m.get("had") or {}, m.get("hhad") or {}
        ttg, crs = m.get("ttg") or {}, m.get("crs") or {}
        print(f"{m.get('matchNumStr','?'):<8}{m.get('matchDate','')[5:]} {m.get('matchTime','')[:5]} "
              f"{m.get('homeTeamAbbName','')[:6]}v{m.get('awayTeamAbbName','')[:6]} "
              f"1x2:{had.get('h','-')}/{had.get('d','-')}/{had.get('a','-')} "
              f"让{hh.get('goalLine','-')}:{hh.get('h','-')}/{hh.get('d','-')}/{hh.get('a','-')} "
              f"ttg:{ttg.get('s1','-')}/{ttg.get('s2','-')} 在售={m.get('sellStatus')}")

if __name__ == "__main__":
    main()
