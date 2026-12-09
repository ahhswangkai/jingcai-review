#!/usr/bin/env python3
"""竞彩赔率抓取（固化版 v1，2026-12-07；2026-12-09 起默认先取 mygoal.top 镜像）
用法：
  python3 fetch_jc.py                     # 默认：先取 mygoal.top 镜像（五个玩法池，含半全场），取不到再取官方接口；输出 /tmp/jc_today.json
  python3 fetch_jc.py had,hhad out.json   # 指定池与输出文件（池只对官方接口生效，镜像恒为五池）
  python3 fetch_jc.py --official out.json # 只走竞彩官方接口
  python3 fetch_jc.py --mirror out.json   # 与默认相同（兼容旧写法）
输出文件带 _source 字段：mygoal-mirror（镜像）/ 缺省（官方）。
镜像的局限：只有当日销售日的场次；没有在售状态、单关标志和官方更新时间；队名是全名（官方是简称）。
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
        sc = m["score"]
        crs.update({"s1sh": str(sc.get("胜其他") or ""), "s1sd": str(sc.get("平其他") or ""), "s1sa": str(sc.get("负其他") or "")})
        hf = m["hafu"]
        hafu = {"hh": hf.get("胜胜"), "hd": hf.get("胜平"), "ha": hf.get("胜负"), "dh": hf.get("平胜"),
                "dd": hf.get("平平"), "da": hf.get("平负"), "ah": hf.get("负胜"), "ad": hf.get("负平"), "aa": hf.get("负负")}
        hafu = {k: (str(v) if v is not None else "") for k, v in hafu.items()}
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
    # 2026-12-09 起默认先取 mygoal.top 镜像（用户指定的竞彩数据首选来源），镜像取不到再回退官方接口；--official 只走官方
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    pool, out = "had,hhad,ttg,crs", None
    for a in argv:                                    # 位置参数可以只给输出文件，也可以给 玩法池,输出文件
        if out is None and ("." in a or "/" in a):
            out = a
        elif pool == "had,hhad,ttg,crs":
            pool = a
    out = out or "/tmp/jc_today.json"
    official_only = "--official" in flags

    d, err = None, None
    if not official_only:
        for attempt in range(2):
            try:
                d = fetch_mirror()
            except Exception as e:
                err = str(e)[:160]
                d = None
            if flat(d):
                break
            print(f"[提示] 第 {attempt + 1} 次镜像未取到场次{'（' + err + '）' if err else ''}")
            import time; time.sleep(2)
        if flat(d):
            print(f"[来源] mygoal.top 镜像，{len(flat(d))} 场（镜像恒为五个玩法池，含半全场；没有在售状态和官方更新时间）")
        else:
            print("[来源] 镜像不可用，改取竞彩官方接口")
    if not flat(d):
        for attempt in range(3):   # 12-08 09:00 实测：官方接口偶发返回 0 场（非报错），直接存盘会让下游脚本读到空文件
            try:
                d = fetch(pool)
            except Exception as e:
                err = str(e)[:160]
                d = None
            if flat(d):
                break
            print(f"[提示] 第 {attempt + 1} 次官方接口未取到场次{'（' + err + '）' if err else '（返回 0 场）'}，2 秒后重试")
            import time; time.sleep(2)
        if flat(d):
            print(f"[来源] 竞彩官方接口，{len(flat(d))} 场")
    rows = flat(d)
    if not rows:
        raise RuntimeError("镜像与官方接口都未取到场次，未写出 " + out + ("（原文件保留）" if os.path.exists(out) else ""))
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
