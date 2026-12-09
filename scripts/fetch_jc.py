#!/usr/bin/env python3
"""竞彩官方赔率抓取（固化版 v1，2026-12-07）
用法：
  python3 fetch_jc.py                 # 全部四池，输出 /tmp/jc_today.json
  python3 fetch_jc.py had,hhad       # 指定池
  python3 fetch_jc.py had,hhad out.json
  python3 fetch_jc.py --mirror            # 强制走 mygoal.top 镜像（官方接口失败时会自动改用它）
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

MIRROR = "https://mygoal.top/api/calc/matches"


def fetch_mirror(timeout=25):
    """官方接口三次失败时的备援：mygoal.top 的竞彩镜像（数据源同样是官方计算器）。
    2026-12-09 10:10 实测：与官方接口逐项比对 7 场 × 43 项，0 项不一致。
    转成官方结构；镜像只含在售当日场次，日期是销售日，开赛时间早于 12:00 的比赛开赛日要顺延一天"""
    import datetime as dt
    req = urllib.request.Request(MIRROR, headers={**HEADERS, "Referer": "https://mygoal.top/calculator", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read().decode())
    if not body.get("success") or not body.get("data"):
        raise RuntimeError(f"镜像无数据：{str(body)[:100]}")
    days = {}
    for m in body["data"]:
        t = m["time"]
        kick = dt.datetime.fromisoformat(m["date"]) + (dt.timedelta(days=1) if t < "12:00:00" else dt.timedelta(0))
        had, hh = m.get("had") or {}, m.get("hhad") or {}
        ttg = {f"s{i}": str(m["goals"][k]) for i, k in enumerate(["0", "1", "2", "3", "4", "5", "6", "7+"])}
        crs = {f"s{int(k.split(':')[0]):02d}s{int(k.split(':')[1]):02d}": str(v) for k, v in m["score"].items() if ":" in k}
        crs.update({"s1sh": str(m["score"].get("胜其他", "")), "s1sd": str(m["score"].get("平其他", "")), "s1sa": str(m["score"].get("负其他", ""))})
        hafu = {"hh": m["hafu"].get("胜胜"), "hd": m["hafu"].get("胜平"), "ha": m["hafu"].get("胜负"), "dh": m["hafu"].get("平胜"),
                "dd": m["hafu"].get("平平"), "da": m["hafu"].get("平负"), "ah": m["hafu"].get("负胜"), "ad": m["hafu"].get("负平"), "aa": m["hafu"].get("负负")}
        row = {"matchNumStr": m["num"], "matchId": m["id"], "matchDate": str(kick.date()), "matchTime": t,
               "homeTeamAbbName": m["homeTeam"], "awayTeamAbbName": m["awayTeam"], "leagueAbbName": m["league"],
               "had": {"h": str(had.get("win", "")), "d": str(had.get("draw", "")), "a": str(had.get("lose", ""))},
               "hhad": {"h": str(hh.get("win", "")), "d": str(hh.get("draw", "")), "a": str(hh.get("lose", "")), "goalLine": hh.get("goalLine", "")},
               "ttg": ttg, "crs": crs, "hafu": hafu, "sellStatus": None}
        days.setdefault(m["date"], []).append(row)
    return {"success": True, "_source": "mygoal-mirror",
            "value": {"matchInfoList": [{"businessDate": k, "matchCount": len(v), "subMatchList": v} for k, v in sorted(days.items())]}}


def flat(d):
    rows = []
    for day in (d or {}).get("value", {}).get("matchInfoList", []):
        for m in day.get("subMatchList", []):
            rows.append(m)
    return rows

def main():
    argv = [a for a in sys.argv[1:] if a != "--mirror"]   # --mirror 可放在任意位置，不占池/输出文件的位置
    pool = argv[0] if argv else "had,hhad,ttg,crs"
    out = argv[1] if len(argv) > 1 else "/tmp/jc_today.json"
    force_mirror = "--mirror" in sys.argv        # --mirror：只取镜像（用于演练备援），此时唯一的位置参数是输出文件
    if force_mirror and argv:
        pool, out = "had,hhad,ttg,crs", argv[0]
    d, err = None, None
    if not force_mirror:
        for attempt in range(3):   # 12-08 09:00 实测：接口偶发返回 0 场（非报错），直接存盘会让下游脚本读到空文件
            try:
                d = fetch(pool)
            except Exception as e:
                err = str(e)[:160]
                d = None
            if flat(d):
                break
            print(f"[提示] 第 {attempt + 1} 次未取到场次{'（' + err + '）' if err else '（返回 0 场）'}，2 秒后重试")
            import time; time.sleep(2)
    rows = flat(d)
    if not rows:
        # 官方接口不可用时改取镜像，输出文件里 _source 标明来源，下游脚本按官方结构照常读取
        try:
            d = fetch_mirror()
        except Exception as e:
            d = None
            print(f"[备援] 镜像也失败：{str(e)[:160]}")
        rows = flat(d)
        if rows:
            print(f"[备援] 官方接口不可用，本次 {len(rows)} 场取自 mygoal.top 镜像（来源标记 _source={d.get('_source')}）")
    if not rows:
        raise RuntimeError(f"官方三次未取到场次、镜像也不可用，未写出 {out}" + ("（原文件保留）" if os.path.exists(out) else ""))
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
