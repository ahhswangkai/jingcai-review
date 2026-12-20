#!/usr/bin/env python3
"""用备援源的市场锚算竞彩各池 EV（2026-12-07；文件名沿用，500 彩票网已于 2026-12-09 停用）
用法：python3 fetch_jc.py && python3 fetch_zgzcw.py && python3 ev_from_500.py <足彩网json>
口径：
  - 让球格：主不胜 z 取 1X2 去水(p_d+p_a)；恰净胜 y 由亚指主流盘口覆盖概率反解；其余为净胜≥w+1
            竞彩让球线与市场主流盘口不同时，按竞彩线对应的格取（让-1 ⇒ 让负=z/让平=y(若w=1)）
  - 总进球：λ 由大小球各盘口覆盖概率最小二乘拟合；8 桶泊松直接给（第33条：校准 0.93~1.06 不另修正）
  - 仅作扫描，过线(>+3%)仍需状态复核（SKILL 第10/18条）
"""
import json, math, sys
from math import exp, factorial


def _rhalf(x):
    """四舍五入到整数（远离零）。不能用 round()：Python 的 round(0.5)=0（银行家舍入），会把四分之一盘的 ±0.25 算成 0"""
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def pois_tot(lam, nmax=12):
    return [exp(-lam) * lam ** n / factorial(n) for n in range(nmax + 1)]


def cover_over(k, p):
    """大小球盘口 k 的大球覆盖概率（半赢按半注）"""
    s = 0.0
    for n, pn in enumerate(p):
        v = max(-1.0, min(1.0, _rhalf((n - k) * 2) / 2))   # -1 / -0.75 / -0.5 / -0.25 / 0 / ... / 1（四分之一盘按半注计）
        s += pn * (v + 1) / 2
    return s


def fit_lambda(ou):
    """没有可用盘口线时返回 None。空输入时误差恒为 0，会返回网格最小值 0.5（12-08 实测把 λ 算成 0.5），不能让它进模型。
    注意：500 的大小球表只有主流盘 1~2 条线，单线也能定 λ，所以不能按"至少几条线"来拦"""
    ou = {k: v for k, v in (ou or {}).items() if v.get("p_over")}
    if not ou:
        return None
    best = None
    for lam10 in range(5, 61):
        lam = lam10 / 10
        p = pois_tot(lam)
        err = sum((cover_over(float(k), p) - v["p_over"]) ** 2 for k, v in ou.items())
        if best is None or err < best[1]:
            best = (lam, err)
    return best[0] if best else None


def cells_ah(g, x, a):
    """返回相对市场主流盘口 w 的三格：净胜≥w+1 / 恰净胜 w / 主不胜"""
    w = int(a["line"]); frac = round(a["line"] - w, 2)
    z = x["p_d"] + x["p_a"]
    if frac == 0.25:
        y = 2 * (a["away_cover"] - z)
    elif frac == 0.5:
        y = a["away_cover"] - z
    else:
        y = None
    if y is None or not (0.05 < y < 0.45):
        return {"z": z, "y": None, "x": None, "w": w, "ok": False}
    return {"z": z, "y": y, "x": 1 - z - y, "w": w, "ok": True}


def fit_model(x, a, ou, nmax=10):
    """独立泊松(λh, λa) 联合拟合：1X2 去水概率(权重1) + 亚指主流盘口客队覆盖概率(权重3，亚盘更锐) + 各大小球盘口(权重1)
    返回 λh, λa, 比分矩阵, 净胜球分布"""
    best = None
    for lh10 in range(5, 61):
        lh = lh10 / 10
        ph = pois_tot(lh, nmax)
        for la10 in range(1, 41):
            la = la10 / 10
            pa = pois_tot(la, nmax)
            H = D = 0.0
            for i in range(nmax + 1):
                D += ph[i] * pa[i]
                H += ph[i] * sum(pa[:i])
            A = 1 - H - D
            err = (H - x["p_h"]) ** 2 + (D - x["p_d"]) ** 2 + (A - x["p_a"]) ** 2
            if a:
                k = -a["line"]          # 亚指主让 line → 以总净胜计的"客队覆盖"= 小于 -line 侧，等价于总进球盘口 cover_over 的镜像
                s = 0.0
                for i in range(nmax + 1):
                    for j in range(nmax + 1):
                        v = max(-1.0, min(1.0, _rhalf((j - i - k) * 2) / 2))   # 客队 +line：净胜(客-主) 与 k 比较（四分之一盘半注）
                        s += ph[i] * pa[j] * (v + 1) / 2
                err += 3 * (s - a["away_cover"]) ** 2
            if ou:
                pt = [sum(ph[i] * pa[n - i] for i in range(n + 1) if i <= nmax and n - i <= nmax) for n in range(2 * nmax + 1)]
                for kk, v in ou.items():
                    err += (cover_over(float(kk), pt) - v["p_over"]) ** 2
            if best is None or err < best[0]:
                best = (err, lh, la, ph, pa)
    err, lh, la, ph, pa = best
    dist = [0.0] * (2 * nmax + 1)
    for i in range(nmax + 1):
        for j in range(nmax + 1):
            dist[i - j + nmax] += ph[i] * pa[j]
    return lh, la, ph, pa, dist, nmax, err


def main():
    if __package__:
        from .settle import goal_line
    else:
        from settle import goal_line
    mk = json.load(open(sys.argv[1] if len(sys.argv) > 1 else "/tmp/market_500.json"))
    jc = json.load(open("/tmp/jc_today.json"))
    rows = [m for day in jc["value"]["matchInfoList"] for m in day["subMatchList"]]
    for m in rows:
        no = m["matchNumStr"]
        g = mk["games"].get(no)
        if not g or not g.get("ouzhi"):
            print(f"{no} 无市场锚"); continue
        x, a, o = g["ouzhi"], g.get("yazhi"), g.get("daxiao") or {}
        hh, ttg = m.get("hhad") or {}, m.get("ttg") or {}
        gl = goal_line(hh.get("goalLine"))
        lh, la, ph, pa, dist, nmax, err = fit_model(x, a, o)
        P = lambda cond: sum(dist[k + nmax] for k in range(-nmax, nmax + 1) if cond(k))
        ev = lambda p, o_: (p * float(o_) - 1) * 100 if o_ not in (None, "-", 0) else float("nan")
        fitH, fitD, fitA = P(lambda k: k > 0), P(lambda k: k == 0), P(lambda k: k < 0)
        print(f"\n{no} {g['home']}v{g['away']} {g['time']} | 中位 {x['h']}/{x['d']}/{x['a']} P={x['p_h']:.3f}/{x['p_d']:.3f}/{x['p_a']:.3f}"
              f" | 亚指主让{a['line'] if a else '-'} 客覆盖{a['away_cover'] if a else 0:.3f} | 拟合λ主={lh} λ客={la} 总={lh+la:.1f} "
              f"拟合1X2={fitH:.3f}/{fitD:.3f}/{fitA:.3f}")
        if gl is None:
            print("   竞彩让球数缺失或无效，待核，跳过让球定价")
        else:
            p_win, p_draw, p_lose = P(lambda k: k + gl > 0), P(lambda k: k + gl == 0), P(lambda k: k + gl < 0)
            print(f"   竞彩让{gl:+d}: {hh.get('h')}/{hh.get('d')}/{hh.get('a')} → p={p_win:.3f}/{p_draw:.3f}/{p_lose:.3f} "
                  f"EV(让胜/让平/让负)={ev(p_win, hh.get('h')):+.1f}%/{ev(p_draw, hh.get('d')):+.1f}%/{ev(p_lose, hh.get('a')):+.1f}%"
                  f"   [纯1X2口径 主不胜={x['p_d']+x['p_a']:.3f}]")
        had = m.get("had") or {}
        print(f"   胜平负 {had.get('h')}/{had.get('d')}/{had.get('a')} → EV={ev(x['p_h'], had.get('h')):+.1f}%/{ev(x['p_d'], had.get('d')):+.1f}%/{ev(x['p_a'], had.get('a')):+.1f}%")
        if ttg:
            p = [sum(ph[i] * pa[n - i] for i in range(n + 1)) for n in range(7)]; p.append(1 - sum(p))
            lam = lh + la
            out = " ".join(f"{i}球@{ttg.get(f's{i}')}:{ev(p[i], ttg.get(f's{i}')):+.1f}%" for i in range(8))
            print(f"   总进球 λ={lh+la:.2f}(市场大小球λ={fit_lambda(o) if o else None}): {out}")
            print(f"   比分最高概率: " + " ".join(f"{i}:{j}({ph[i]*pa[j]*100:.1f}%)" for i, j in
                  sorted(((i, j) for i in range(6) for j in range(6)), key=lambda t: -ph[t[0]] * pa[t[1]])[:4]))


if __name__ == "__main__":
    main()
