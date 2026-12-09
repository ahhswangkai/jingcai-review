#!/usr/bin/env python3
"""澳客网数据抓取（两种模式）。

一、竞彩保存量 / 必发成交（12-07 建）
  python3 fetch_okooo.py list            # 列出首页推荐场次及澳客 match id
  python3 fetch_okooo.py 1335618         # 输出该场竞彩保存量分布 + 必发成交三列
  12-08 更正：必发"成交数据"（价位/成交量/庄家盈亏）是有数据的（12-07 上午查时为空），
  为空的只是"买家挂牌/卖家挂牌"四列。成交量不要当作挂牌价用。

二、市场锚（12-08 建）：输出与 fetch_500.py 同构的 json，可作 500 的替代源
  python3 fetch_okooo.py market /tmp/market_oko.json            # 全部在售场次
  python3 fetch_okooo.py market /tmp/market_oko.json 周一001 周一002   # 只抓指定场次
  python3 fetch_okooo.py market /tmp/market_oko.json 周一 --force      # 忽略 30 分钟缓存重抓
  场次与竞彩编号的对应取自澳客"竞足赛程"页（data-ordercn="周一001" ↔ data-mid），并与体彩接口的开赛时间核对。
  竞彩接口文件默认 /tmp/jc_today.json，可用环境变量 JC_FILE 改。

口径要点：
  - 只用手机版页 m.okooo.com/match/odds.php（欧赔）、handicap.php（亚盘），数据内嵌在 HTML 里；
    电脑版 /odds/ 页数据靠脚本加载、/overunder/ 页直接 405，都拿不到
  - **没有大小球**：免费页面的"大小球"页签是付费内容 → 输出里 daxiao 恒为 {}，总进球的 λ 仍须来自 betexplorer / 500
  - 免费只给约 25 家主流公司（公司名打码，如"威**尔"），不是百家全表；中位数的样本比 500 / BE 少
  - 亚盘每家只有一条当前主盘（初盘 + 即时），不是"每家 × 全部盘口"的梯子
  - exchange 取欧赔表"必*"行的即时价（挂牌价，与 betexplorer 交易所口径一致）；
    交易页的必发成交价/成交量另存 exchange_matched（两者可以差很多，见 12-08 威尼斯v萨索洛）
  - 请求间隔 ≥4 秒；遇到 405 / 阻断页立即停止并保存已完成部分，重跑会跳过 30 分钟内抓过的场次
"""
import datetime as _dt
import json
import os
import re
import statistics
import subprocess
import sys
import time

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
MUA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
       "Version/17.0 Mobile/15E148 Safari/604.1")
GAP = 4          # 两次请求的最小间隔（秒）
FRESH = 1800     # 已有结果多长时间内不重抓（秒）

# 亚盘盘口文字 → 让球数（正=主让）。"受"开头 = 主队受让，取负
LINE_TXT = {"平手": 0, "平/半": 0.25, "半球": 0.5, "半/一": 0.75, "一球": 1, "一/球半": 1.25, "球半": 1.5,
            "球半/两": 1.75, "两球": 2, "两/两半": 2.25, "两半": 2.5, "两半/三": 2.75, "三球": 3,
            "三/三半": 3.25, "三半": 3.5, "三半/四": 3.75, "四球": 4, "四/四半": 4.25, "四半": 4.5,
            "四半/五": 4.75, "五球": 5}
EXCLUDE_1X2 = ("竞**方", "9***均")      # 竞彩官方、99家平均，不并入庄家中位（必发单列到 exchange）
EXCLUDE_PID_1X2 = {2, 24}


def curl(url, referer="https://www.okooo.com/", ua=UA):
    out = subprocess.run(["curl", "-s", "-m", "25", "-A", ua, "-H", "Accept: text/html", "-H",
                          "Accept-Language: zh-CN,zh;q=0.9", "-H", f"Referer: {referer}",
                          "-w", "\n%{http_code}", url], capture_output=True)
    raw = out.stdout
    try:
        s = raw.decode("utf-8")
    except UnicodeDecodeError:
        s = raw.decode("gb18030", "ignore")
    body, _, code = s.rpartition("\n")
    return (int(code) if code.strip().isdigit() else 0), body


_last = [0.0]


def throttled(url, referer="https://www.okooo.com/", ua=UA):
    """带最小间隔的请求；返回 (status, html)。被 WAF 拦截时 status=405 或正文含阻断提示"""
    wait = GAP - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    st, s = curl(url, referer, ua)
    _last[0] = time.time()
    return st, s


def blocked(st, s):
    return st in (403, 405, 429) or "您的访问被阻断" in s[:4000] or (st != 200 and len(s) < 3000)


def list_matches():
    """首页推荐场次：每个 <a href="/soccer/match/{id}/history/"> 的链接正文里有联赛与两队名。"""
    s = curl("https://www.okooo.com/")[1]
    parts = re.split(r'<a href="/soccer/match/(\d+)/history/"', s)
    seen = {}
    for i in range(1, len(parts) - 1, 2):
        mid, body = parts[i], parts[i + 1]
        names = re.findall(r'alt="([^"]+)"', body)
        league = re.search(r'class="league">([^<]+)<', body)
        if mid not in seen and len(names) >= 2:
            seen[mid] = f"{league.group(1) if league else '?'} {names[0]} v {names[1]}"
    for mid, text in seen.items():
        print(mid, text)
    if not seen:
        print("未解析到场次（可能被 WAF 拦截或页面改版）")


def fetch(mid):
    s = curl(f"https://www.okooo.com/soccer/match/{mid}/exchanges/", f"https://www.okooo.com/soccer/match/{mid}/history/")[1]
    title = re.findall(r"<title>(.*?)</title>", s, flags=re.S)
    print(mid, title[0].strip() if title else "(无标题)")
    if "405" in (title[0] if title else "") or len(s) < 5000:
        print("  被 WAF 拦截（405），稍后重试")
        return None
    tables = re.findall(r"<table[^>]*>(.*?)</table>", s, flags=re.S)
    res = None
    for tb in tables:
        rows = [[re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).replace("&nbsp;", "").strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, flags=re.S)]
                for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, flags=re.S)]
        if not any("挂牌量" in c for r in rows[:2] for c in r):
            continue
        for r in rows[2:5]:   # 仅主/平/客三行；其后的大球/小球行是 99 家平均大小球概率，不是竞彩保存量
            if len(r) < 13:
                continue
            pick, bf = r[0], r[1:8]
            jc = r[8:13]
            print(f"  {pick}: 竞彩赔率 {jc[0]} | 竞彩保存量 {jc[1]} | 打出时庄家盈亏 {jc[2]} | 保存人气 {jc[3]} | 做单人气比例 {jc[4]}"
                  f" | 必发[买价 买量 卖价 卖量 成交价 成交量 庄家盈亏] {' '.join(bf) if any(bf) else '空'}")
            if res is None:
                res = {}
            res[pick] = {"odds": jc[0], "saved": jc[1], "pl_if_hit": jc[2], "popularity": jc[3], "share": jc[4], "betfair": bf}
    return res


# ---------------------------------------------------------------- 市场锚模式
def jc_rows(path):
    d = json.load(open(path))
    return [m for day in d["value"]["matchInfoList"] for m in day["subMatchList"]]


def okooo_jc_map():
    """澳客竞足赛程页：{'周一001': {'mid', 'time', 'league', 'home', 'away'}}"""
    st, s = throttled("https://www.okooo.com/jingcai/")
    if blocked(st, s):
        raise RuntimeError(f"竞足赛程页被拦截（HTTP {st}），请 1 小时后再试")
    out = {}
    hits = list(re.finditer(r'data-mid="(\d+)"[^>]{0,300}?data-ordercn="([^"]+)"', s))
    for i, m in enumerate(hits):
        blk = s[m.end(): hits[i + 1].start() if i + 1 < len(hits) else m.end() + 20000]
        tm = re.search(r'比赛时间[:：]\s*([\d\-]+ [\d:]+)', blk)
        league = re.search(r'class="saiming[^"]*"[^>]*title="([^"]+)"', blk)
        names = re.findall(r'class="zhum[^"]*" title="([^"]+)"', blk)
        if tm and len(names) >= 2:
            out[m.group(2)] = {"mid": m.group(1), "time": tm.group(1).strip(), "league": league.group(1) if league else "",
                               "home": names[0], "away": names[1]}
    return out


def _num(td, key, tag="span"):
    m = re.search(r'<%s[^>]*type="%s"\s*>([\d.]*)<' % (tag, key), td)
    return float(m.group(1)) if m and m.group(1) else None


def parse_1x2(s):
    """手机版欧赔表：每行 = 公司 | 初赔 胜平负 | 即时 胜平负"""
    rows, unknown = [], set()
    for m in re.finditer(r"pid=(\d+)&(?:amp;)?Type=odds'\"\s*>(.*?)</tr>", s, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", m.group(2), re.S)
        if len(tds) < 3:
            continue
        co = re.sub(r"<[^>]+>", "", tds[0]).strip()
        rows.append({"co": co, "pid": int(m.group(1)),
                     "open": [_num(tds[1], k) for k in ("sheng", "ping", "fu")],
                     "vals": [_num(tds[2], k) for k in ("xinsheng", "xinping", "xinfu")]})
        if not co:
            unknown.add(m.group(1))
    return rows


def parse_ah(s):
    """手机版亚盘表：每行 = 公司 | 初盘 主水 盘口 客水 | 即时 主水 盘口 客水"""
    rows, unknown = [], set()
    for m in re.finditer(r"pid=(\d+)&(?:amp;)?Type=Handicap'\"\s*>(.*?)</tr>", s, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", m.group(2), re.S)
        if len(tds) < 3:
            continue
        co = re.sub(r"<[^>]+>", "", tds[0]).strip()
        row = {"co": co, "pid": int(m.group(1))}
        for col, (zh, em, ke) in (("open", ("zhu", "chu", "ke")), ("now", ("xinzhu", "xin", "xinke"))):
            td = tds[1 if col == "open" else 2]
            e = re.search(r'<em[^>]*type="%s"\s*>([^<]*)<' % em, td)
            txt = e.group(1).strip() if e else ""
            neg = txt.startswith("受")
            ln = LINE_TXT.get(txt[1:] if neg else txt)
            if txt and ln is None:
                unknown.add(txt)
            row[col] = {"hw": _num(td, zh), "line": (-ln if neg else ln) if ln is not None else None, "aw": _num(td, ke)}
        rows.append(row)
    return rows, unknown


def medians_1x2(rows):
    H, D, A = [], [], []
    for r in rows:
        v = r["vals"]
        if r["co"] in EXCLUDE_1X2 or r["pid"] in EXCLUDE_PID_1X2 or r["co"].startswith(("必", "Betfair")):
            continue
        if None in v[:3] or min(v[:3]) <= 1.0:
            continue
        H.append(v[0]); D.append(v[1]); A.append(v[2])
    if not H:
        return None
    h, d, a = (round(statistics.median(v), 3) for v in (H, D, A))
    inv = [1 / h, 1 / d, 1 / a]
    s = sum(inv)
    return {"h": h, "d": d, "a": a, "n": len(H), "p_h": inv[0] / s, "p_d": inv[1] / s, "p_a": inv[2] / s}


def medians_ah(rows):
    """与 fetch_500.medians_ah 同口径：主流盘口=出现家数最多的盘口，水位取中位；line>0=主让，<0=主受让"""
    by_line = {}
    for r in rows:
        n = r["now"]
        if r["co"] == "平均指数" or r["co"].startswith(("必", "Betfair")) or n["line"] is None or None in (n["hw"], n["aw"]):
            continue
        if n["hw"] <= 1.0 or n["aw"] <= 1.0:
            continue
        by_line.setdefault(n["line"], []).append((n["hw"], n["aw"]))
    if not by_line:
        return None
    ln = max(by_line, key=lambda k: len(by_line[k]))
    lst = by_line[ln]
    hw, aw = round(statistics.median([x[0] for x in lst]), 3), round(statistics.median([x[1] for x in lst]), 3)
    ph, pa = 1 / (1 + hw), 1 / (1 + aw)
    return {"line": ln, "n": len(lst), "hw": hw, "aw": aw, "away_cover": pa / (ph + pa),
            "lines": {str(k): len(v) for k, v in sorted(by_line.items())}}


def cells(x, a):
    """与 fetch_500.cells 相同：1X2 去水概率 + 亚指覆盖概率 反解让球格（相对主流盘口 w）"""
    if not x or not a or a["line"] <= 0:
        return None
    w = int(a["line"])
    z = x["p_d"] + x["p_a"]
    frac = round(a["line"] - w, 2)
    if frac == 0.25:
        y = 2 * (a["away_cover"] - z)
    elif frac == 0.5:
        y = a["away_cover"] - z
    else:
        y = None
    return {"w": w, "z": z, "y": y, "x": (1 - z - y) if y is not None else None,
            "consistent": y is not None and 0.1 < y < 0.4}


def parse_matched(s):
    """交易盈亏页：必发成交（价位/成交量/庄家盈亏）+ 竞彩保存量。返回 (matched, saved, 列是否齐全)"""
    tables = re.findall(r"<table[^>]*>(.*?)</table>", s, flags=re.S)
    for tb in tables:
        rows = [[re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).replace("&nbsp;", "").strip()
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, flags=re.S)]
                for r in re.findall(r"<tr[^>]*>(.*?)</tr>", tb, flags=re.S)]
        if not any("挂牌量" in c for r in rows[:2] for c in r):
            continue
        matched, saved = {}, {}
        order = []
        for r in rows[2:5]:
            if len(r) < 13 or not r[0]:
                continue
            pick = r[0]
            key = "d" if "平" in pick else ("h" if not order else "a")
            order.append(pick)
            def f(x):
                try:
                    return float(x.replace(",", ""))
                except (ValueError, AttributeError):
                    return None
            matched[key] = {"price": f(r[5]), "vol": f(r[6]), "pl": f(r[7])} if any(r[5:8]) else None
            saved[key] = {"odds": r[8], "saved": f(r[9]), "pl": f(r[10]), "pop": f(r[11]), "share": f(r[12].rstrip("%"))}
        return matched, saved, True
    return {}, {}, False


def market(out_path, picks):
    force = "--force" in picks
    picks = [p for p in picks if not p.startswith("--")]
    jc_path = os.environ.get("JC_FILE") or "/tmp/jc_today.json"
    rows = jc_rows(jc_path)
    if picks:
        rows = [m for m in rows if any(m["matchNumStr"] == p or m["matchNumStr"].startswith(p) or m["matchNumStr"].endswith(p) for p in picks)]
    if not rows:
        print("没有匹配的场次"); return
    res = json.load(open(out_path)) if os.path.exists(out_path) else {}
    res.setdefault("source", "okooo")
    games = res.setdefault("games", {})
    omp = okooo_jc_map()
    print(f"澳客竞足赛程 {len(omp)} 场；本次 {len(rows)} 场")
    now = time.time()
    for m in rows:
        no = m["matchNumStr"]
        old = games.get(no)
        if old and not force and now - old.get("ts", 0) < FRESH:
            print(f"{no} {old['home']}v{old['away']} {FRESH // 60} 分钟内已抓，跳过"); continue
        o = omp.get(no)
        if not o:
            print(f"{no} 澳客竞足赛程里没有对应场次，跳过"); continue
        jc_time = f"{m['matchDate']} {m['matchTime']}"[:16]
        if o["time"][:16] != jc_time:
            print(f"{no} 开赛时间不一致（澳客 {o['time']} vs 体彩 {jc_time}），跳过"); continue
        mid = o["mid"]
        st, s1 = throttled(f"https://m.okooo.com/match/odds.php?MatchID={mid}", ua=MUA)
        if blocked(st, s1):
            print(f"!! 第 {no} 场欧赔页被拦截（HTTP {st}，{len(s1)} 字节），停止本次抓取"); break
        st2, s2 = throttled(f"https://m.okooo.com/match/handicap.php?MatchID={mid}", ua=MUA)
        ah_ok = not blocked(st2, s2)
        errs = [] if ah_ok else [f"亚盘页异常(HTTP {st2})"]
        st, s3 = throttled(f"https://www.okooo.com/soccer/match/{mid}/exchanges/", f"https://www.okooo.com/soccer/match/{mid}/history/")
        if blocked(st, s3):
            s3 = ""
        r1 = parse_1x2(s1)
        r2, unknown = parse_ah(s2)
        matched, saved, has_tbl = parse_matched(s3)
        ex = next((r["vals"][:3] for r in r1 if r["co"].startswith("必") and None not in r["vals"][:3]), None)
        x = medians_1x2(r1)
        a = medians_ah(r2) if ah_ok else None
        if not x:
            print(f"{no} 欧赔表未解析到公司行（{len(r1)} 行），跳过"); continue
        g = {"home": o["home"], "away": o["away"], "fid": mid, "time": jc_time[5:], "league": o["league"],
             "ouzhi": x, "ouzhi_n": x["n"],
             "daxiao": {}, "daxiao_n": 0,                      # 澳客免费页无大小球
             "yazhi": a, "yazhi_n": (a["n"] if a else 0),
             "exchange": ex, "cells": cells(x, a),
             "exchange_matched": matched or None, "jc_saved": saved or None,
             "rows1x2": [[r["co"], r["pid"]] + r["open"] + r["vals"] for r in r1],
             "ah_rows": [[r["co"], r["pid"], r["open"]["line"], r["open"]["hw"], r["open"]["aw"],
                          r["now"]["line"], r["now"]["hw"], r["now"]["aw"]] for r in r2],
             "okooo_err": errs + ([f"未知盘口文字 {sorted(unknown)}"] if unknown else [])
                          + ([] if has_tbl else ["交易页未解析到必发/竞彩表"])
                          + ([] if any(matched.values()) else ["必发成交列为空（距开赛较远时为空，赛前 2~3 小时内才有）"]),
             "ts": now}
        games[no] = g
        json.dump(res, open(out_path, "w"), ensure_ascii=False)
        print(f"{no} {g['home']}v{g['away']} {g['time']} | 欧赔中位 {x['h']}/{x['d']}/{x['a']} (n={x['n']}) "
              f"P={x['p_h']:.3f}/{x['p_d']:.3f}/{x['p_a']:.3f} | 必发挂牌 {ex} | 成交 "
              + (", ".join(f"{k}:{v['price']}/{v['vol']}" for k, v in matched.items() if v) if any(matched.values()) else "无")
              + " | 亚盘 " + (f"{'主让' if a['line'] > 0 else ('主受让' if a['line'] < 0 else '平手')}{abs(a['line'])} 水{a['hw']}/{a['aw']} 客覆盖{a['away_cover']:.3f} 盘口分布{a['lines']}" if a else "无")
              + (f" | [注] {g['okooo_err']}" if g["okooo_err"] else ""), flush=True)
    print(f"已保存 {out_path}（{len(games)} 场）")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] == "list":
        list_matches()
    elif args[0] == "market":
        market(args[1], args[2:])
    else:
        for i, a in enumerate(args):
            if i:
                time.sleep(4)
            fetch(a)
