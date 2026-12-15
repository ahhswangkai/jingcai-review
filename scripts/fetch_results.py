#!/usr/bin/env python3
"""赛果双源抓取（固化版 v1，2026-12-14）

背景：复盘取赛果的来源换过多次（竞彩官方接口 12-07 起返回 403，betexplorer
赛果页 12-12 抓到 0 字节）。12-13 实测可用的一组双源是 ESPN 记分板接口和
livescore.com 比分页，这里固定下来，省得每次重写解析。

用法：
  python3 fetch_results.py 20261213                 # 默认联赛，输出到 stdout
  python3 fetch_results.py 20261213 out.json        # 同时存文件
  python3 fetch_results.py 20261213 - por.1,usa.1   # 追加联赛代码

日期按 UTC 填。竞彩销售日的凌晨场（北京时间 00:00~06:00）要用前一天的 UTC 日期。

两处的局限：
  - ESPN 按联赛取，联赛代码不在列表里的场次查不到（12-13 的日职乙磐田一场即如此）。
  - livescore 只有队名、比分和状态，没有开球时间，要靠队名和联赛对应到竞彩场次。
  - 两处一致才满足 settle.py 的双源要求；只有一处的场次写"单源"，不作正式结算。
"""
import datetime
import json
import sys
import urllib.request

import requests

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/120.0 Safari/537.36")
LEAGUES = ["eng.1", "ger.1", "esp.1", "ita.1", "fra.1", "ned.1", "por.1",
           "nor.1", "swe.1", "jpn.1", "aus.1", "usa.1", "gre.1", "tur.1",
           "bel.1", "sui.1", "aut.1", "den.1", "eng.2", "ger.2", "ita.2", "esp.2",
           "fra.2", "ned.2"]  # 12-15 补：法乙、荷乙凌晨场默认表缺席，曾导致 001/003 只有单源

def espn(date, leagues):
    out = []
    for lg in leagues:
        url = (f"https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}"
               f"/scoreboard?dates={date}&limit=200")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA,
                                                      "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=25) as resp:
                raw = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                import gzip
                raw = gzip.decompress(raw)
            data = json.loads(raw)
        except Exception as e:  # 单个联赛失败不影响其它联赛
            print(f"ESPN {lg} 取数失败: {type(e).__name__}", file=sys.stderr)
            continue
        for ev in data.get("events", []):
            st = ev.get("status", {}).get("type", {})
            comp = ev.get("competitions", [{}])[0]
            home = away = None
            for c in comp.get("competitors", []):
                if c.get("homeAway") == "home":
                    home = c
                elif c.get("homeAway") == "away":
                    away = c
            if not home or not away:
                continue
            out.append({
                "source": "espn", "league": lg,
                "home": home["team"].get("displayName", ""),
                "away": away["team"].get("displayName", ""),
                "hs": home.get("score"), "as": away.get("score"),
                "state": st.get("state"), "detail": st.get("shortDetail") or st.get("detail"),
                "ft": st.get("name") == "STATUS_FULL_TIME" or st.get("state") == "post",
            })
    return out

def livescore(date):
    url = (f"https://prod-cdn-mev-api.livescore.com/v1/api/app/date/soccer/{date}/0"
           f"?countryCode=CN&locale=en&MD=1")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as resp:
        raw = resp.read()
    if resp.headers.get("Content-Encoding") == "gzip":
        import gzip
        raw = gzip.decompress(raw)
    data = json.loads(raw)

    def names(t):
        return " ".join(str(x.get("Nm", "")) for x in t if isinstance(x, dict))

    out = []
    for stage in data.get("Stages", []):
        for ev in stage.get("Events", []):
            tr1, tr2 = ev.get("Tr1"), ev.get("Tr2")
            if tr1 is None or tr2 is None:
                continue
            out.append({
                "source": "livescore", "league": stage.get("Snm", ""),
                "home": names(ev.get("T1", [])), "away": names(ev.get("T2", [])),
                "hs": tr1, "as": tr2,
                "state": ev.get("Eps"), "detail": ev.get("ESd"),
                "ft": str(ev.get("Eps", "")).upper() in ("FT", "FT_PEN"),
            })
    return out

def main():
    date = sys.argv[1] if len(sys.argv) > 1 else datetime.datetime.utcnow().strftime("%Y%m%d")
    leagues = LEAGUES
    if len(sys.argv) > 3 and sys.argv[2] == "-":
        leagues = list(dict.fromkeys(LEAGUES + sys.argv[3].split(",")))
    rows = espn(date, leagues) + livescore(date)
    rows.sort(key=lambda r: (r["source"], r["league"], r["home"]))
    for r in rows:
        if r["hs"] is None:
            continue
        print(f"{r['source']:10} {r['league']:16} {r['home']} {r['hs']}:{r['as']} {r['away']}"
              f" | {r['detail'] or r['state']}")
    if len(sys.argv) > 2 and sys.argv[2] not in ("-",):
        json.dump(rows, open(sys.argv[2], "w"), ensure_ascii=False, indent=1)
        print(f"已保存 {len(rows)} 场到 {sys.argv[2]}", file=sys.stderr)
    print(f"合计 {len(rows)} 场（ESPN {sum(r['source'] == 'espn' for r in rows)}，"
          f"livescore {sum(r['source'] == 'livescore' for r in rows)}）", file=sys.stderr)

if __name__ == "__main__":
    main()
