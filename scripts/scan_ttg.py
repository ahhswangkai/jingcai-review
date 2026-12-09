"""总进球（TTG）专用扫描：三种概率口径取区间
  A. 泊松：主源（足彩网等多家中位）大小球反解的 λ
  B. 泊松：betexplorer 大小球反解的 λ
  C. 市场梯子差分：P(k球) = P(大 k-0.5) - P(大 k+0.5)，分别用 BE 中位、BE 交易所、主源大小球（不依赖泊松形状）
用法：python3 scan_ttg.py <主源json> <be.json|-> <jc.json> [周一|周二]   # 第二参数给 "-" 表示不用 betexplorer（第55条）
"""
import json, sys
from math import exp, factorial

mk = json.load(open(sys.argv[1]))["games"]
be = json.load(open(sys.argv[2])) if len(sys.argv) > 2 and sys.argv[2] not in ("-", "") else {}
jc = json.load(open(sys.argv[3]))
day = sys.argv[4] if len(sys.argv) > 4 else None
rows = [m for d in jc["value"]["matchInfoList"] for m in d["subMatchList"] if (not day or m["matchNumStr"].startswith(day))]


def pois(lam, k):
    return exp(-lam) * lam ** k / factorial(k)


def pois_tot(lam):
    return [pois(lam, k) for k in range(8)] + [0.0]


from ev_from_500 import cover_over, pois_tot   # 复用已校验的覆盖函数（四分之一盘按半注）


def fit_lambda(ou, key="p_over"):
    best = None
    for l100 in range(30, 601):
        lam = l100 / 100
        p = pois_tot(lam)
        err = sum((cover_over(float(k), p) - v[key]) ** 2 for k, v in ou.items() if v.get(key))
        if best is None or err < best[1]:
            best = (lam, err)
    return best[0] if best and best[1] < 0.01 else None


def ladder_dist(ou, key="p_over"):
    """用 x.5 线差分得到各进球数概率：P(k球)=P(大k-0.5)-P(大k+0.5)。
    返回 (dist, ok)：dist[k] 为 k 球概率、dist[7] 为 7+；ok[k] 表示该格是否由完整线得出（缺线时为 None）。
    竞彩总进球只到 7+，7+ 概率 = P(大6.5)（有 6.5 线即可，7.5 线非必需）"""
    g = {}
    for k, v in ou.items():
        ln = float(k)
        if v.get(key) and abs(ln - (int(ln) + 0.5)) < 1e-6:
            g[int(ln)] = v[key]          # g[n] = P(大 n+0.5) = P(≥ n+1)
    dist, ok = [None] * 8, [False] * 8
    prev = None
    for n in range(7):                  # 0~6 球：需要 0.5 ~ n+0.5 各线齐全
        if n not in g:
            break
        dist[n] = (1.0 if prev is None else prev) - g[n]
        ok[n] = True
        prev = g[n]
    if 6 in g:                          # 7+ = P(大6.5)；若有 7.5 线则拆出 7 球单格
        if 7 in g:
            dist[7] = g[6] - g[7]; ok[7] = True
        else:
            dist[7] = g[6]; ok[7] = True
    # 5 球及以上：对应的 5.5/6.5 线水位极端（大球 1.0x、小球几十倍）、家数少，去水误差被差分放大，
    # 实测会算出"6球 0.5%、7+ 9.4%"这类倒挂 → 这些格只用泊松口径（7+ 另按第37条尾部校准）
    for k in (5, 6, 7):
        ok[k] = False
    return dist, ok


TAIL = 0.85        # 7+ 格尾部校准系数（SKILL 第37条）

for m in rows:
    no = m["matchNumStr"][-3:]
    g = mk.get(no) or mk.get(m["matchNumStr"])
    b = be.get(no)
    ttg = m.get("ttg") or {}
    if not ttg:
        continue
    dists, names, oks = [], [], []
    if g and g.get("daxiao"):
        l5 = fit_lambda(g["daxiao"])
        if l5:
            dists.append([pois(l5, k) for k in range(7)] + [1 - sum(pois(l5, k) for k in range(7))]); names.append(f"泊松λ主源={l5}"); oks.append([True] * 8)
        d, ok = ladder_dist(g["daxiao"])
        if any(ok):
            dists.append(d); names.append("主源梯子差分"); oks.append(ok)
    if b and b.get("ou"):
        lb = fit_lambda(b["ou"])
        if lb:
            dists.append([pois(lb, k) for k in range(7)] + [1 - sum(pois(lb, k) for k in range(7))]); names.append(f"泊松λBE={lb}"); oks.append([True] * 8)
        for key, nm in (("p_over", "BE梯子差分"), ("ex_p_over", "BE交易所梯子差分")):
            d, ok = ladder_dist(b["ou"], key)
            if any(ok):
                dists.append(d); names.append(nm); oks.append(ok)
    if not dists:
        print(f"{m['matchNumStr']} 无大小球数据"); continue
    print(f"\n==== {m['matchNumStr']} {g['home'] if g else ''}v{g['away'] if g else ''} {m['matchTime'][:5]}  口径: {names}")
    best = []
    for k in range(8):
        o = float(ttg.get(f"s{k}", 0) or 0)
        if o <= 0:
            continue
        cal = TAIL if k == 7 else 1.0
        valid = [p for p, ok in zip(dists, oks) if p[k] is not None and (len(oks) == 1 or ok[k])]
        if not valid:
            continue
        evs = [p[k] * cal * o * 100 - 100 for p in valid]
        best.append((min(evs), max(evs), k, o, min(p[k] for p in valid) * cal))
        print(f"   {k}球@{o:g}  EV {min(evs):+.1f}% ~ {max(evs):+.1f}%   (p {min(p[k] for p in valid)*cal*100:.1f}%~{max(p[k] for p in valid)*cal*100:.1f}%, {len(valid)}/{len(dists)}口径)")
    best.sort(reverse=True)
    lo, hi, k, o, p = best[0]
    flag = "【全部口径≥+3%】" if lo >= 3 else ("【最高口径≥+3%，有口径为负】" if hi >= 3 else "")
    print(f"   最优: {k}球@{o:g} EV {lo:+.1f}%~{hi:+.1f}% {flag}")
