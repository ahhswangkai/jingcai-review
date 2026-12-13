#!/usr/bin/env python3
"""平局五步结构筛选（规则库第 70 条 / draw-playbook.md §1）。

用法:
    python3 draw_scan.py <市场json> <竞彩json> [周日] [--fit]

输入与每日流程一致:
    python3 fetch_jc.py had,hhad,ttg,crs,hafu /tmp/jc.json
    python3 fetch_zgzcw.py /tmp/market.json /tmp/jc.json

默认只做五步硬门槛的「通过 / 卡在哪一步」清单；加 --fit 才跑
Dixon-Coles 定价层核对（网格搜索较慢，第 63 条）。
脚本只输出结构性筛选结果与证据链，不产出投注单、不串关、不下注。
"""
import sys, json, math

DAY_DEFAULT = None
RHO = -0.10


def dew3(h, d, a):
    inv = [1/float(h), 1/float(d), 1/float(a)]
    s = sum(inv)
    return [x/s for x in inv], s - 1


def crs_draw(j):
    """竞彩比分池的平局比分格去水分布。"""
    c = j.get('crs') or {}
    keys = [('s00s00','0-0'), ('s01s01','1-1'), ('s02s02','2-2'), ('s03s03','3-3')]
    ps = {}
    for k, lab in keys:
        if k in c and float(c[k]) > 0:
            ps[lab] = 1/float(c[k])
    if 's1sd' in c and float(c['s1sd']) > 0:
        ps['平其他'] = 1/float(c['s1sd'])
    s = sum(ps.values())
    return ({k: v/s for k, v in ps.items()} if s else {}), s


def ttg_lambda(j):
    """总进球池去水后反推期望总进球。"""
    t = j.get('ttg') or {}
    inv = {k: 1/float(v) for k, v in t.items()
           if k.startswith('s') and k[1:].isdigit() and float(v) > 0}
    s = sum(inv.values())
    if not s:
        return None
    p = {k: v/s for k, v in inv.items()}
    return sum(int(k[1:])*v for k, v in p.items())


def dc_matrix(lh, la, rho=RHO, maxg=8):
    """Dixon-Coles 低比分修正的比分矩阵（第 63、33、47 条）。"""
    po = lambda k, l: math.exp(-l)*l**k/math.factorial(k)
    M = {}
    for i in range(maxg+1):
        for j in range(maxg+1):
            v = po(i, lh)*po(j, la)
            if (i, j) == (0, 0):   v *= 1 - lh*la*rho
            elif (i, j) == (0, 1): v *= 1 + lh*rho
            elif (i, j) == (1, 0): v *= 1 + la*rho
            elif (i, j) == (1, 1): v *= 1 - rho
            M[(i, j)] = v
    z = sum(M.values())
    return {k: v/z for k, v in M.items()}


def fit_lambda(p_h, p_d, p_a, p_over25, rho=RHO):
    """网格拟合主客进球预期，返回 DC 平局概率供定价层核对。"""
    best = None
    for lh in [x/100 for x in range(30, 301, 2)]:
        for la in [x/100 for x in range(30, 261, 2)]:
            M = dc_matrix(lh, la, rho)
            ph = sum(v for (i, j), v in M.items() if i > j)
            pd = sum(v for (i, j), v in M.items() if i == j)
            pa = 1 - ph - pd
            po = sum(v for (i, j), v in M.items() if i + j > 2)
            e = (ph-p_h)**2 + (pd-p_d)**2 + (pa-p_a)**2 + (po-p_over25)**2
            if best is None or e < best[0]:
                best = (e, lh, la, pd)
    return best


def build(mk, jc, day):
    rows = [m for d in jc['value']['matchInfoList'] for m in d['subMatchList']]
    n2r = {r['matchNumStr']: r for r in rows}
    out = []
    for num, g in mk.items():
        if day and not num.startswith(day):
            continue
        j = n2r.get(num)
        if not j or not (j.get('had') or {}).get('d'):
            continue
        oz = g['ouzhi']
        ph, pd, pa = oz['p_h'], oz['p_d'], oz['p_a']
        first = g.get('first_1x2') or [oz['h'], oz['d'], oz['a']]
        yz = g.get('yazhi') or {}
        dx = g.get('daxiao') or {}
        mainline = max(dx, key=lambda k: dx[k]['n']) if dx else None
        p_over25 = dx['2.5']['p_over'] if '2.5' in dx else (
            dx[mainline]['p_over'] if mainline else None)
        cps, _ = crs_draw(j)
        lam_ttg = ttg_lambda(j)
        jc_d = float(j['had']['d'])
        jp, _ = dew3(j['had']['h'], j['had']['d'], j['had']['a'])
        line = yz.get('line') or 0
        first_line = g.get('first_ah_line') or 0
        dd = float(oz['d']) - float(first[1])
        o = dict(num=num, t=g['time'], lg=g['league'], home=g['home'], away=g['away'],
                 ph=ph, pd=pd, pa=pa, oz_d=oz['d'], first_d=first[1], dd=dd,
                 jc_d=jc_d, jp_d=jp[1], fair=1/pd,
                 gap=abs(ph-pa), line=line, first_line=first_line,
                 retreat=first_line-line, away_cover=yz.get('away_cover'),
                 mainline=mainline, p_over25=p_over25, lam_ttg=lam_ttg,
                 r11=cps.get('1-1', 0)/max(cps.get('0-0', 1e-9), 1e-9),
                 cps=cps)
        o['gates'] = gates(o)
        out.append(o)
    return out


def gates(o):
    """五步硬门槛，返回 {步: (是否通过, 证据文本)}。"""
    r = {}
    r[1] = (o['gap'] <= 0.08 and abs(o['line']) <= 0.25,
            f"|p主-p客|={o['gap']:.3f} 亚盘={o['line']}")
    weak = min(o['ph'], o['pa'])
    r[2] = (weak >= 0.28 and o['pd'] >= 0.26,
            f"弱方={weak*100:.1f}% 平={o['pd']*100:.1f}%")
    r[3] = (o['r11'] >= 1.5 and (o['lam_ttg'] or 0) >= 2.2,
            f"1-1/0-0={o['r11']:.2f} TTG期望={o['lam_ttg']}")
    r[4] = (o['mainline'] is not None and float(o['mainline']) <= 2.5
            and (o['p_over25'] if o['p_over25'] is not None else 1) < 0.50,
            f"大小球={o['mainline']} 大球P={o['p_over25']:.3f}" if o['p_over25'] is not None
            else f"大小球={o['mainline']} 大球P=无")
    stable = abs(o['first_line'] - o['line']) < 0.01 or o['retreat'] < 0
    r[5] = (o['dd'] <= 0 and float(o['oz_d']) <= 5.00 and stable,
            f"平赔{float(o['first_d']):.2f}→{o['oz_d']}(Δ{o['dd']:+.2f}) "
            f"{'初终盘一致' if abs(o['first_line']-o['line'])<0.01 else '退盘'+format(o['retreat'],'+.2f')}")
    return r


def overrun(o):
    """归一化超标幅度（第 70 条）：卡步比较用，越小越贴近通过。"""
    weak = min(o['ph'], o['pa'])
    d1 = max(0, o['gap']-0.08)/0.08 + max(0, abs(o['line'])-0.25)/0.25
    d2 = max(0, 0.28-weak)/0.28 + max(0, 0.26-o['pd'])/0.26
    d4 = (max(0, float(o['mainline'])-2.5)/2.5 if o['mainline'] else 0) + \
         (max(0, (o['p_over25'] or 1)-0.50)/0.50)
    return d1 + d2 + d4


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    fit = '--fit' in sys.argv
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    mk = json.load(open(args[0]))['games']
    jc = json.load(open(args[1]))
    day = args[2] if len(args) > 2 else DAY_DEFAULT
    out = build(mk, jc, day)
    print(f"销售日 {day or '全部'} | 可评场次 {len(out)}")
    print("门槛(第70条): 1差≤0.08&亚盘≤0.25 2弱方≥28%&平≥26% "
          "3比值≥1.5&期望≥2.2 4线≤2.5&大球P<0.50 5平赔未上调&≤5.00&初终一致或退盘")
    groups = {}
    for o in out:
        passed = [k for k in sorted(o['gates']) if o['gates'][k][0]]
        groups.setdefault(len(passed), []).append((o, passed))
    for n in sorted(groups, reverse=True):
        print(f"\n=== 通过 {n}/5 步（{len(groups[n])} 场）===")
        rows = groups[n]
        if n < 5:
            rows.sort(key=lambda x: overrun(x[0]))
        for o, passed in rows:
            failed = [k for k in sorted(o['gates']) if not o['gates'][k][0]]
            tag = '全部通过' if n == 5 else '卡在 ' + ','.join(map(str, failed)) + ' 步'
            extra = f" 超标幅度{overrun(o):.3f}" if n < 5 else ''
            print(f"{o['num']} {o['t'][5:16]} {o['lg'][:4]:5s} "
                  f"{o['home'][:8]}v{o['away'][:8]:8s} 平{o['pd']*100:4.1f}% "
                  f"SP{o['jc_d']:4.2f} 通过{passed} | {tag}{extra}")
            if failed:
                print('        ' + ' ; '.join(f"第{k}步:{o['gates'][k][1]}" for k in failed))

    if fit:
        print("\n=== 定价层核对（第 63 条；DC 网格搜索，较慢）===")
        print("场次 去水平% 竞彩去水平% DC平% 竞彩平SP 去水公平赔 折价%")
        for o in sorted(out, key=lambda x: -x['pd']):
            f = fit_lambda(o['ph'], o['pd'], o['pa'],
                           o['p_over25'] if o['p_over25'] is not None else 0.5)
            if not f:
                continue
            print(f"{o['num']} {o['pd']*100:6.1f} {o['jp_d']*100:9.1f} "
                  f"{f[3]*100:5.1f} {o['jc_d']:8.2f} {o['fair']:9.2f} "
                  f"{(o['jc_d']/o['fair']-1)*100:+6.1f}")
        print("说明: 竞彩折价为负且 DC平%≈去水平% 时，市场已隐含低比分修正，不存在可捡的差。")

    print("\n只输出结构性筛选结果与证据链；不产出投注单、不串关、不下注。")


if __name__ == '__main__':
    main()
