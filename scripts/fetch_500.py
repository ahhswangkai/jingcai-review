#!/usr/bin/env python3
"""500彩票网 市场锚抓取（备援源，2026-12-07；**2026-12-09 已停用，入口 main() 只报错退出，见 SKILL 第 53 条**）
保留下来的、仍被其它脚本 import 的函数：curl / medians_1x2 / medians_ou / medians_ah / cells
以下为停用前的原说明：
betexplorer 限流/不可得时的第二平台。用法：
  1) python3 fetch_jc.py /tmp/jc_today.json        # 先拿竞彩场次（脚本会自动读它）
  2) python3 fetch_500.py [输出json]               # 默认 /tmp/market_500.json
  3) python3 fetch_500.py out.json 2026-12-08     # 指定开赛日（北京时间）
口径要点：
  - 欧赔取百家表中位（剔除"官*"竞彩官方行），竞彩拟合偏置由第32条规则处理
  - 大小球取各盘口的大/小中位 → 反解总进球 λ（第33条：λ必须来自大小球线）
  - 亚指取主流盘口（出现次数最多的盘口）+ 该盘口水位中位，可反解 让胜/让平/让负 三格概率
  - 页面为 GBK 编码；用 curl 抓取（urllib 会被 403）
  - 场次映射：按开赛时间(分钟级)对齐，队名做宽松包含校验；对不上的场次打印警告并跳过
"""
import json, re, statistics, subprocess, sys, time
from collections import Counter

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"


def curl(url, timeout=25):
    r = subprocess.run(["curl", "-s", "-m", str(timeout), "-A", UA, "-H", "Referer: https://odds.500.com/", url],
                       capture_output=True)
    return r.stdout.decode("gbk", "ignore")


def challenged(html):
    """500 的反爬校验页：返回一段设置 EO_Bot_Ssid 的脚本而不是赔率表（12-09 07:15 实测整站 987 字节）"""
    return ("EO_Bot" in html) or (len(html) < 2000 and "oddsComparison" not in html and "tr" not in html)


def jc_rows(jc_path):
    d = json.load(open(jc_path))
    rows = []
    for day in d["value"]["matchInfoList"]:
        for m in day["subMatchList"]:
            rows.append(m)
    return rows


def schedule(date):
    s = curl(f"https://live.500.com/wanchang.php?e={date}")
    out = []
    for fid, gy, body in re.findall(r'<tr id="a(\d+)" gy="([^"]+)"[^>]*>(.*?)</tr>', s, flags=re.S):
        tm = re.search(r"(\d\d-\d\d \d\d:\d\d)", body)
        if tm:
            lg, h, a = gy.split(",")
            out.append({"id": fid, "league": lg, "home": h, "away": a, "time": tm.group(1)})
    return out


def name_ok(jc, s500):
    """竞彩简称 与 500 队名 宽松匹配：互相包含 或 共享任意一个字"""
    jh, ja = jc.get("homeTeamAbbName", ""), jc.get("awayTeamAbbName", "")
    sh, sa = s500["home"], s500["away"]
    def ok(x, y):
        return (x and y) and (x in y or y in x or any(c in y for c in x if c not in "FC"))
    return ok(jh, sh) and ok(ja, sa)


def parse_table(html, kind):
    """每家公司一个 <tr class="tr1">；内嵌 pl_table_data 的第一行=即时盘，第二行=初盘（若有）"""
    rows = []
    chunks = re.split(r'<tr class="tr1"', html)[1:]   # 按公司行切分（内嵌表格有自己的 </tr>，不能按 </tr> 截断）
    for blk in chunks:
        co = re.search(r'class="tb_plgs".*?title="([^"]*)"', blk, flags=re.S)   # 欧赔 title 在 td 上，大小/亚指 title 在 a 上
        nested = re.search(r'<table[^>]*class="pl_table_data"[^>]*>(.*?)</table>', blk, flags=re.S)
        if not co or not nested:
            continue
        trs = re.findall(r"<tr[^>]*>(.*?)</tr>", nested.group(1), flags=re.S)
        vals = []
        for tr in trs[:2]:
            cells = re.findall(r"<td([^>]*)>(.*?)</td>", tr, flags=re.S)
            txt = [re.sub(r"<[^>]+>", "", t).replace("&nbsp;", "").strip() for a, t in cells if "tb_tdul_more" not in t]   # 剔除"变盘次数"列
            v = [float(re.match(r"([\d.]+)", t).group(1)) for t in txt if re.match(r"^[\d.]+[↑↓]?$", t)]
            vals.append(v)
        # 盘口方向：亚指表盘口文字以"受"开头=主队受让（客队让球），否则=主队让球。ref 属性只有绝对值，不能直接当"主让"用
        lines = re.findall(r'ref="(-?[\d.]+)"[^>]*>([^<]*)<', nested.group(1))
        # vals=即时盘（第二行；大小/亚指表只有一行，第二行即当前盘）；open=初盘
        ln = None
        if lines:
            ln = abs(float(lines[0][0]))
            if kind == "yazhi" and lines[0][1].strip().startswith("受"):
                ln = -ln          # 负=主队受让（客让）
        rows.append({"co": co.group(1), "vals": vals[1] if len(vals) > 1 else vals[0], "open": vals[0], "line": ln})
    return rows


def medians_1x2(rows):
    H, D, A = [], [], []
    for r in rows:
        if r["co"].startswith("官") or r["co"].startswith("必") or len(r["vals"]) < 3:   # 剔除竞彩官方行与交易所行（必发单列）
            continue
        h, d, a = r["vals"][:3]
        if min(h, d, a) > 1.0:
            H.append(h); D.append(d); A.append(a)
    if not H:
        return None
    h, d, a = statistics.median(H), statistics.median(D), statistics.median(A)
    inv = [1 / h, 1 / d, 1 / a]
    s = sum(inv)
    return {"h": h, "d": d, "a": a, "n": len(H), "p_h": inv[0] / s, "p_d": inv[1] / s, "p_a": inv[2] / s}


def medians_ou(rows):
    by_line = {}
    for r in rows:
        if len(r["vals"]) >= 2 and r["line"]:   # 整/半球盘：[大水, 盘口, 小水]；四分之一盘(2.5/3 等)：[大水, 小水]
            ou_ = (r["vals"][0], r["vals"][2]) if len(r["vals"]) >= 3 else (r["vals"][0], r["vals"][1])
            by_line.setdefault(r["line"], []).append(ou_)
    out = {}
    for ln, lst in by_line.items():
        if len(lst) < 3:
            continue
        o, u = statistics.median([x[0] for x in lst]), statistics.median([x[1] for x in lst])
        po, pu = 1 / (1 + o), 1 / (1 + u)
        out[str(ln)] = {"over": o, "under": u, "n": len(lst), "p_over": po / (po + pu)}
    return out


def medians_ah(rows):
    """亚指：取出现家数最多的盘口，水位取中位。line>0=主让，line<0=主受让（客让）。
    返回 away_cover = 客队一侧（无论让或受让）的"覆盖概率"（半赢按半注计，按比例去水）。
    盘口 w（如 一球=1.0）        ：away_cover = z + 0.5y（z=主不胜, y=主恰净胜 w；走盘算半注）
    盘口 w.25（如 一球/球半=1.25）：away_cover = z + 0.75y
    盘口 w.5（如 球半=1.5）      ：away_cover = z + y
    盘口 w.75（如 球半/两=1.75）  ：away_cover = z + y + 0.25·P(恰净胜 w+1)
    盘口 整数（如 一球=1.0）      ：away_cover 只在 z 与 x(净胜≥w+1) 之间分配，不含 y"""
    by_line = {}
    for r in rows:
        if len(r["vals"]) >= 2 and r["line"] is not None:   # 主水 盘口(文字) 客水 [变盘次数]；平手盘 line=0 也是合法盘（12-09 足彩网接入时发现 0 被当成缺项丢掉）
            by_line.setdefault(r["line"], []).append((r["vals"][0], r["vals"][1]))
    if not by_line:
        return None
    ln = max(by_line, key=lambda k: len(by_line[k]))   # 主流盘口
    lst = by_line[ln]
    hw, aw = statistics.median([x[0] for x in lst]), statistics.median([x[1] for x in lst])
    ph, pa = 1 / (1 + hw), 1 / (1 + aw)
    return {"line": ln, "n": len(lst), "hw": hw, "aw": aw, "away_cover": pa / (ph + pa),
            "lines": {str(k): len(v) for k, v in sorted(by_line.items())}}


def cells(x, a):
    """用 1X2 去水概率 + 亚指覆盖概率 反解 让球格（相对市场主流盘口 w）：
    z=主不胜(让负，若竞彩让-1则同格)，y=主恰净胜 w，x=净胜≥w+1。"""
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


def main():
    """2026-12-09 起停用：用户决定放弃 500 彩票网（整站反爬校验页持续）。本文件只保留下面的口径函数供其它脚本 import。"""
    raise SystemExit("fetch_500.py 已停用（2026-12-09，放弃 500 彩票网）。\n"
                     "  市场锚：python3 fetch_zgzcw.py <out.json> <jc.json>（欧赔/亚盘/大小球，多家中位）\n"
                     "          python3 fetch_okooo.py market <out.json> 周三（交易所挂牌与成交）\n"
                     "          JC_DAY=周三 python3 fetch_market.py <out.json>（大小球梯子与交易所价）\n"
                     "  交叉核对：python3 fetch_mygoal.py check <足彩网json>\n"
                     "  赛果：    python3 fetch_mygoal.py results <销售日>")


def _main_disabled():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "/tmp/market_500.json"
    date = sys.argv[2] if len(sys.argv) > 2 else None
    jc_path = "/tmp/jc_today.json"
    jc = jc_rows(jc_path)
    if not date:
        date = sorted({m["matchDate"] for m in jc if m.get("matchDate")})[0]   # 在售状态码会变(0/1/2)，只按开赛日取
    # 500 完场页的 e 参数是它自己的"销售日"，中午前后会滚动（12-07 实测：同一批 12-08 凌晨场次，上午在 e=12-08、11:50 移到 e=12-07），
    # 所以把 前一天/当天/后一天 三页合并后再按时间+队名匹配，按 id 去重
    import datetime as _dt
    d0 = _dt.date.fromisoformat(date)
    sch, seen = [], set()
    for dd in (-1, 0, 1):
        for x in schedule(str(d0 + _dt.timedelta(days=dd))):
            if x["id"] not in seen:
                seen.add(x["id"]); sch.append(x)
    res = {"date": date, "games": {}}
    for m in jc:
        no = m["matchNumStr"]
        hhmm = m["matchTime"][:5]
        cands = [s for s in sch if s["time"].endswith(hhmm) and name_ok(m, s)]
        same_day = [s for s in cands if s["time"][:5] == date[5:]]      # 三页合并后相邻日的同时辰场次会混进来，优先取当天
        if same_day:
            cands = same_day
        if len(cands) != 1:
            print(f"{no} {m.get('homeTeamAbbName')}v{m.get('awayTeamAbbName')} {hhmm} 映射候选{len(cands)}个，跳过（请手工核对）")
            continue
        s = cands[0]
        g = {"home": s["home"], "away": s["away"], "fid": s["id"], "time": s["time"], "league": s["league"]}
        for kind, fn in (("ouzhi", medians_1x2), ("daxiao", medians_ou), ("yazhi", medians_ah)):
            rows = parse_table(curl(f"https://odds.500.com/fenxi/{kind}-{s['id']}.shtml"), kind)
            g[kind] = fn(rows)
            g[kind + "_n"] = len(rows)
            if kind == "ouzhi":
                ex = next((r for r in rows if r["co"].startswith("必")), None)   # 交易所(必发)即时价，不并入庄家中位
                g["exchange"] = ex["vals"][:3] if ex and len(ex["vals"]) >= 3 else None
            time.sleep(0.8)
        res["games"][no] = g
        x = g["ouzhi"]; o = g["daxiao"]; a = g["yazhi"]
        if x is None:
            # 12-09 07:15：整站返回校验页时三张表都解析为空，原代码在此处崩溃（'NoneType' is not subscriptable）。
            # 校验页说明已被反爬盯上，按约定立即停止、不重试、进入冷却，保留已抓到的场次
            print(f"{no} 欧赔表为空（多半是 500 返回了反爬校验页），停止本轮，已抓 {len(res['games'])} 场")
            break
        c = cells(x, a)
        g["cells"] = c
        ou = " ".join(f"{k}:{v['p_over']:.3f}" for k, v in sorted((o or {}).items(), key=lambda kv: float(kv[0])))
        ah = f"主流盘 {'主让' if a['line'] > 0 else '主受让'}{abs(a['line'])} 水{a['hw']}/{a['aw']} 客队一侧覆盖{a['away_cover']:.3f} 盘口分布{a['lines']}" if a else "无"
        hh = m.get("hhad") or {}
        print(f"{no} {s['home']}v{s['away']} {s['time'][6:]} 竞彩让{hh.get('goalLine')} {hh.get('h')}/{hh.get('d')}/{hh.get('a')}")
        print(f"   欧赔中位 {x['h']}/{x['d']}/{x['a']} (n={x['n']}) P={x['p_h']:.3f}/{x['p_d']:.3f}/{x['p_a']:.3f} | 交易所 {g.get('exchange')} | 大球P {ou} | {ah}")
        if c:
            if c["y"] is not None:
                print(f"   市场格(主让{c['w']}): 净胜≥{c['w']+1}={c['x']:.3f} 恰净胜{c['w']}={c['y']:.3f} 主不胜={c['z']:.3f}  一致性={'OK' if c['consistent'] else '1X2与亚指不一致，恰净胜格失真'}")
            else:
                print(f"   市场格(主让{c['w']}): 主不胜={c['z']:.3f}（整盘口无半赢项，恰净胜格由泊松拟合给）")
        print(flush=True)
    json.dump(res, open(out_path, "w"), ensure_ascii=False, indent=1)
    print(f"已保存 {out_path}")


if __name__ == "__main__":
    main()
