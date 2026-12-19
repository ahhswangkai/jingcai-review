#!/usr/bin/env python3
"""足彩网（zgzcw）欧亚指数接口抓取（2026-12-09 实测可用，一次请求返回当日全部场次）
来源：POST https://plzx.zgzcw.com/odds/oyzs_ajax.action  （type=jc 竞彩场次 / qb 全部；issue=竞彩销售日）
每家公司同时给 欧赔(胜平负)、亚盘(盘口+水位)、大小球(盘口+水位)，并带初盘（FIRST_*）。
用法：
  python3 fetch_jc.py had,hhad,ttg,crs /tmp/jc_today.json     # 先拿竞彩场次
  python3 fetch_zgzcw.py [out.json] [jc.json]                 # 默认 /tmp/market_zz.json
  自动配对拿不准（提示映射候选不止一个）时手工指定：ZZ_OVERRIDE="周三001=4669723" python3 fetch_zgzcw.py ...
  python3 fetch_zgzcw.py history <场次号|场次ID> [公司id=3]    # 该场赔率变化历史（亚盘/欧赔/大小球三张表）
口径：
  - 口径函数直接 import fetch_500（中位、主流盘口、市场格反解），输出与 500 文件同构，可直接喂 scan_day.py / ev_from_500.py
  - 亚盘 HANDICAP 为负=主让，转成本仓库约定 line>0=主让
  - 公司名在接口里是打码的（如 澳*、易*），只按家数取中位，不点名公司
  - 大小球每家只有一条主盘，所以 daxiao 通常只有一个盘口线
  - exchange 恒为 None（本接口不含交易所）
"""
import json, os, re, statistics, subprocess, sys

URL = "https://plzx.zgzcw.com/odds/oyzs_ajax.action"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
COMPANYS = "1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,22,136"


def curl(args, timeout=30):
    r = subprocess.run(["curl", "-s", "-m", str(timeout), "-A", UA,
                        "-H", "Referer: https://plzx.zgzcw.com/",
                        "-H", "X-Requested-With: XMLHttpRequest"] + args, capture_output=True)
    return r.stdout.decode("utf-8", "ignore")


def query(issue, typ="jc"):
    body = curl(["--data-urlencode", f"type={typ}", "--data-urlencode", f"issue={issue}",
                 "--data-urlencode", "date=", "--data-urlencode", f"companys={COMPANYS}", URL])
    try:
        return json.loads(body)
    except Exception:
        raise RuntimeError(f"足彩网接口返回非 JSON（{len(body)} 字节）：{body[:120]!r}")


def jc_rows(path):
    d = json.load(open(path))
    return [m for day in d["value"]["matchInfoList"] for m in day["subMatchList"]]


def name_ok(jc, s):
    """竞彩简称与足彩网队名宽松匹配：互相包含，或共享除 F/C 外的任意一个字"""
    jh, ja = jc.get("homeTeamAbbName", ""), jc.get("awayTeamAbbName", "")
    def ok(x, y):
        return (x and y) and (x in y or y in x or any(c in y for c in x if c not in "FC"))
    return ok(jh, s["HOST_NAME"]) and ok(ja, s["GUEST_NAME"])


def exact_ok(jc, s):
    """严格匹配：竞彩简称是足彩网队名的一部分（或反过来）"""
    jh, ja = jc.get("homeTeamAbbName", ""), jc.get("awayTeamAbbName", "")
    def ok(x, y):
        return (x and y) and (x in y or y in x)
    return ok(jh, s["HOST_NAME"]) and ok(ja, s["GUEST_NAME"])


def f(v):
    """接口用 0 表示缺项"""
    return float(v) if v not in (None, 0, "0", "") else None


def rows_1x2(odds):
    return [{"co": o["COMPANY_NAME"], "vals": [o["WIN"], o["SAME"], o["LOST"]], "open": [f(o.get("FIRST_WIN")), f(o.get("FIRST_SAME")), f(o.get("FIRST_LOST"))]}
            for o in odds if min(f(o.get("WIN")) or 0, f(o.get("SAME")) or 0, f(o.get("LOST")) or 0) > 1.0]


def rows_ou(odds):
    return [{"co": o["COMPANY_NAME"], "line": f(o.get("DW_HANDICAP")), "vals": [f(o.get("BIG")), f(o.get("SMALL"))],
             "open": [f(o.get("FIRST_BIG")), f(o.get("FIRST_SMALL"))]}
            for o in odds if f(o.get("DW_HANDICAP")) and f(o.get("BIG")) and f(o.get("SMALL"))]


def f0(v):
    """盘口值：0 是合法盘（平手盘），只有 None/空串才算缺项"""
    return float(v) if v not in (None, "") else None


def rows_ah(odds):
    return [{"co": o["COMPANY_NAME"], "line": -f0(o.get("HANDICAP")) + 0.0, "vals": [f(o.get("HOST")), f(o.get("GUEST"))],
             "open": [f(o.get("FIRST_HOST")), f(o.get("FIRST_GUEST"))]}
            for o in odds if f0(o.get("HANDICAP")) is not None and f(o.get("HOST")) and f(o.get("GUEST"))]


def med_open(rows, k):
    v = [r["open"][k] for r in rows if r["open"][k]]
    return round(statistics.median(v), 3) if v else None


def main():
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from fetch_500 import medians_1x2, medians_ou, medians_ah, cells
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/market_zz.json"
    jc_path = sys.argv[2] if len(sys.argv) > 2 else "/tmp/jc_today.json"
    jc = jc_rows(jc_path)
    if not jc:
        raise RuntimeError(f"{jc_path} 里没有竞彩场次")
    days = sorted({m["matchDate"] for m in jc if m.get("matchDate")})
    if not days:
        raise RuntimeError("竞彩文件里没有 matchDate")
    import datetime as _dt
    issues = set()
    for dd in days:
        d0 = _dt.date.fromisoformat(dd)
        issues |= {str(d0), str(d0 - _dt.timedelta(days=1))}   # 销售日=开赛日 或 开赛日前一天
    pool, seen = [], set()
    for issue in sorted(issues):
        for typ in ("jc", "qb"):
            try:
                data = query(issue, typ)
            except RuntimeError as e:
                print(f"[提示] issue={issue} type={typ}：{e}")
                continue
            if data:
                for m in data:
                    if m["ID"] not in seen:
                        seen.add(m["ID"]); pool.append(m)
                break
    if not pool:
        raise RuntimeError("足彩网接口两次查询都没有返回场次")
    # 记录整批取数完成时间，供赛前两次快照核对顺序。单次调价时间另查 history。
    res = {"source": "zgzcw", "issues": sorted(issues), "games": {},
           "fetched_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds")}
    for m in jc:
        no = m["matchNumStr"]
        # 自动配对拿不准时手工指定：ZZ_OVERRIDE="周三001=4669723,周四002=1234567"（等号右边是足彩网场次 ID）
        ov = dict(x.split("=") for x in os.environ.get("ZZ_OVERRIDE", "").split(",") if "=" in x)
        cands = [s for s in pool if str(s["ID"]) == ov.get(no)] if no in ov else \
            [s for s in pool if s["MATCH_TIME"][11:16] == m["matchTime"][:5] and name_ok(m, s)]
        s = None
        if cands:
            # 同时辰候选可能不止一个（共享一个字即算宽松匹配）：优先取队名互相包含的；并列则不猜
            exact = [c for c in cands if exact_ok(m, c)]
            if len(exact) == 1 or (not exact and len(cands) == 1):
                s = exact[0] if exact else cands[0]
        if s is None:
            names = "、".join(f"{c['HOST_NAME']}v{c['GUEST_NAME']}(id {c['ID']})" for c in cands) or "无"
            print(f"{no} {m.get('homeTeamAbbName')}v{m.get('awayTeamAbbName')} {m['matchTime'][:5]} 映射候选{len(cands)}个（{names}），跳过（请手工核对）")
            continue
        odds = [o for o in s.get("listOdds") or [] if len(o) > 2]
        r1, ro, ra = rows_1x2(odds), rows_ou(odds), rows_ah(odds)
        g = {"home": s["HOST_NAME"], "away": s["GUEST_NAME"], "fid": str(s["ID"]), "time": s["MATCH_TIME"][:16],
             "league": s["LEAGUE_NAME_SIMPLY"],
             "ouzhi": medians_1x2(r1), "ouzhi_n": len(r1), "daxiao": medians_ou(ro), "daxiao_n": len(ro),
             "yazhi": medians_ah(ra), "yazhi_n": len(ra), "exchange": None,
             "first_1x2": [med_open(r1, k) for k in range(3)], "first_ou": [med_open(ro, k) for k in range(2)], "first_ah": [med_open(ra, k) for k in range(2)]}
        if g["yazhi"]:
            # 初盘盘口（主让为正），与即时主流盘口相比即"升盘/降盘"
            fl = [-f0(o["FIRST_HANDICAP"]) for o in odds if f0(o.get("FIRST_HANDICAP")) is not None]
            g["first_ah_line"] = statistics.median(fl) if fl else None
        x = g["ouzhi"]
        if x is None:
            print(f"{no} 欧赔为空，跳过该场")
            continue
        g["cells"] = cells(x, g["yazhi"])
        res["games"][no] = g
        o, a = g["daxiao"] or {}, g["yazhi"]
        ou = " ".join(f"{k}:{v['p_over']:.3f}" for k, v in sorted(o.items(), key=lambda kv: float(kv[0])))
        ah = f"主流盘 {'主让' if a['line'] > 0 else ('平手盘' if a['line'] == 0 else '主受让')}{abs(a['line']) if a['line'] else ''} 水{a['hw']}/{a['aw']} 客队一侧覆盖{a['away_cover']:.3f} 盘口分布{a['lines']}" if a else "无"
        print(f"{no} {s['HOST_NAME']}v{s['GUEST_NAME']} {g['time'][5:]} {s['LEAGUE_NAME_SIMPLY']}")
        print(f"   欧赔中位 {x['h']}/{x['d']}/{x['a']} (n={x['n']}) 初盘中位 {'/'.join(str(v) for v in g['first_1x2'])} | 大球P {ou or '无'} (n={g['daxiao_n']}) | {ah}")
    json.dump(res, open(out_path, "w"), ensure_ascii=False, indent=1)
    print(f"已保存 {out_path}，共 {len(res['games'])} 场（接口返回 {len(pool)} 场）")


def history(arg, company="3"):
    """赔率变化历史页：https://plzx.zgzcw.com/change/<公司id>/<场次ID>，三张表=亚盘/欧赔/大小球"""
    body = curl([f"https://plzx.zgzcw.com/change/{company}/{arg}"])
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(body, "html.parser")
    found = 0
    for tb in soup.find_all("table"):
        trs = tb.find_all("tr")
        head = [c.get_text(strip=True) for c in trs[0].find_all(["td", "th"])] if trs else []
        if not head or head[0] != "变换时间" or len(trs) < 2:
            continue
        found += 1
        print(" | ".join(head))
        for r in trs[1:]:
            print("   " + " | ".join(c.get_text(strip=True) for c in r.find_all(["td", "th"])))
    if not found:
        print(f"没有读到变化表（页面 {len(body)} 字节）。公司 id 需为该场有盘的公司，如 3/5/8/9/10/11")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "history":
        history(sys.argv[2] if len(sys.argv) > 2 else "", sys.argv[3] if len(sys.argv) > 3 else "3")
    else:
        main()
