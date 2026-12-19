#!/usr/bin/env python3
"""平局五步结构筛选（规则库第 70 条 / draw-playbook.md §1）。

用法:
    python3 draw_scan.py <市场json> <竞彩json> [周日] [--fit]

输入与每日流程一致:
    python3 fetch_jc.py had,hhad,ttg,crs,hafu /tmp/jc.json
    python3 fetch_zgzcw.py /tmp/market.json /tmp/jc.json

默认只做五步硬门槛的「通过 / 卡在哪一步」清单；加 --fit 才跑
Dixon-Coles 定价层核对（网格搜索较慢，第 71 条）。
脚本只输出结构性筛选结果与证据链，不产出投注单、不串关、不下注。
"""
import sys, json, math

DAY_DEFAULT = None
RHO = -0.10


def number(value):
    """保留真实的零盘口，缺失值不补零。"""
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (ValueError, TypeError):
        return None
    return value if math.isfinite(value) else None


def _odds(value):
    value = number(value)
    return value if value is not None and value > 0 else None


def _show(value, spec='g'):
    return format(value, spec) if value is not None else '缺失'


def line_change(first_line, line):
    """正数主让、负数客让。同侧比较让幅，跨零换边单列。"""
    first_line, line = number(first_line), number(line)
    if first_line is None or line is None:
        return '未知'
    if first_line == line:
        return '持平'
    if first_line * line < 0:
        return '换边'
    return '退盘' if abs(line) < abs(first_line) else '升盘'


def dew3(h, d, a):
    inv = [1/float(h), 1/float(d), 1/float(a)]
    s = sum(inv)
    return [x/s for x in inv], s - 1


def crs_draw(j):
    """竞彩比分池的平局比分格去水分布。"""
    c = j.get('crs') or {}
    keys = [('s00s00','0-0'), ('s01s01','1-1'), ('s02s02','2-2'), ('s03s03','3-3')]
    ps = {}
    for k, lab in keys + [('s1sd', '平其他')]:
        price = _odds(c.get(k))
        if price is not None:
            ps[lab] = 1/price
    s = sum(ps.values())
    return ({k: v/s for k, v in ps.items()} if s else {}), s


def ttg_lambda(j):
    """总进球池去水后反推期望总进球。"""
    t = j.get('ttg') or {}
    odds = [_odds(t.get(f's{i}')) for i in range(8)]
    if None in odds:  # 缺格时重新归一会扭曲期望
        return None
    inv = [1/v for v in odds]
    return sum(i*v for i, v in enumerate(inv)) / sum(inv)


def _over_prob(dx, key):
    prob = number((dx.get(key) or {}).get('p_over'))
    return prob if prob is not None and 0 < prob < 1 else None


def dc_matrix(lh, la, rho=RHO, maxg=8):
    """Dixon-Coles 低比分修正的比分矩阵（第 71、33、47 条）。"""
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
    # 同一周几的场次编号每周复用。按开球日和分钟匹配，旧数据缺时间才按编号。
    indexed = {}
    for r in rows:
        date, time = r.get('matchDate'), r.get('matchTime')
        kickoff = f"{date} {time[:5]}" if date and time else None
        indexed[r['matchNumStr'], kickoff] = r
    out = []
    for num, g in mk.items():
        if day and not num.startswith(day):
            continue
        kickoff = (g.get('time') or '')[:16]
        j = indexed.get((num, kickoff)) or indexed.get((num, None))
        if not j:
            continue
        had = j.get('had') or {}
        jc_prices = [_odds(had.get(k)) for k in ('h', 'd', 'a')]
        oz = g.get('ouzhi') or {}
        ph, pd, pa = [number(oz.get(k)) for k in ('p_h', 'p_d', 'p_a')]
        if None in jc_prices or not all(p is not None and 0 < p < 1 for p in (ph, pd, pa)):
            continue
        first = g.get('first_1x2') or []
        first_d = _odds(first[1]) if len(first) >= 2 else None
        oz_d = _odds(oz.get('d'))
        yz = g.get('yazhi') or {}
        dx = g.get('daxiao') or {}
        counts = {k: number((v or {}).get('n')) for k, v in dx.items()}
        most = max((n for n in counts.values() if n and n > 0), default=0)
        leaders = [k for k, n in counts.items() if most and n == most]
        mainline = leaders[0] if len(leaders) == 1 else None
        # 第4步只看主盘本身，DC 目标是至少3球，只可用真实2.5线。
        p_over_main = _over_prob(dx, mainline)
        p_over25 = _over_prob(dx, '2.5')
        cps, _ = crs_draw(j)
        lam_ttg = ttg_lambda(j)
        jc_d = jc_prices[1]
        jp, _ = dew3(*jc_prices)
        line = number(yz.get('line'))
        first_line = number(g.get('first_ah_line'))
        change = line_change(first_line, line)
        dd = oz_d - first_d if None not in (oz_d, first_d) else None
        o = dict(num=num, t=g.get('time') or '', lg=g['league'], home=g['home'], away=g['away'],
                 ph=ph, pd=pd, pa=pa, oz_d=oz_d, first_d=first_d, dd=dd,
                 jc_d=jc_d, jp_d=jp[1], fair=1/pd,
                 gap=abs(ph-pa), line=line, first_line=first_line,
                 line_change=change, away_cover=yz.get('away_cover'),
                 retreat=None if change in ('未知', '换边') else abs(first_line)-abs(line),
                 mainline=mainline, tied_lines=leaders if len(leaders) > 1 else [],
                 p_over_main=p_over_main, p_over25=p_over25, lam_ttg=lam_ttg,
                 r11=cps['1-1']/cps['0-0'] if '1-1' in cps and '0-0' in cps else None,
                 cps=cps)
        o['gates'] = gates(o)
        o['candidate'] = all(o['gates'][k][0] for k in range(1, 6))
        out.append(o)
    return out


def _at_least(value, limit):
    """仅对含等号的阈值容忍浮点尾差，如 0.40 - 0.32 = 0.08000000000000002。"""
    return value is not None and (value >= limit or math.isclose(value, limit, abs_tol=1e-12, rel_tol=0))


def gates(o):
    """五步硬门槛，返回 {步: (是否通过, 证据文本)}。"""
    r = {}
    r[1] = (_at_least(0.08, o['gap']) and o['line'] is not None and abs(o['line']) <= 0.25,
            f"|p主-p客|={o['gap']:.3f} 亚盘={_show(o['line'])}")
    weak = min(o['ph'], o['pa'])
    r[2] = (_at_least(weak, 0.28) and _at_least(o['pd'], 0.26),
            f"弱方={weak*100:.1f}% 平={o['pd']*100:.1f}%")
    ratio, lam = o['r11'], o['lam_ttg']
    r[3] = (_at_least(ratio, 1.5) and _at_least(lam, 2.2),
            f"1-1/0-0={_show(ratio, '.2f')} TTG期望={_show(lam, '.3f')}")
    main, prob = number(o['mainline']), o['p_over_main']
    r[4] = (main is not None and main <= 2.5 and prob is not None and prob < 0.50,
            f"主盘={_show(main)} 主盘大球P={_show(prob, '.4f')}")
    if o.get('tied_lines'):
        r[4] = (False, '主盘家数并列，待核实 ' + '/'.join(map(str, o['tied_lines'])))
    change = o['line_change']
    r[5] = (o['dd'] is not None and o['dd'] <= 0 and o['oz_d'] <= 5.00
            and change in ('持平', '退盘'),
            f"平赔{_show(o['first_d'], '.2f')}→{_show(o['oz_d'], '.2f')} "
            f"亚盘{_show(o['first_line'])}→{_show(o['line'])}（{change}）")
    return r


def overrun(o):
    """归一化超标幅度（第 70 条）：卡步比较用，越小越贴近通过。"""
    weak = min(o['ph'], o['pa'])
    if None in (o['line'], number(o['mainline']), o['p_over_main']):
        return None
    d1 = max(0, o['gap']-0.08)/0.08 + max(0, abs(o['line'])-0.25)/0.25
    d2 = max(0, 0.28-weak)/0.28 + max(0, 0.26-o['pd'])/0.26
    d4 = (max(0, float(o['mainline'])-2.5)/2.5
          + max(0, o['p_over_main']-0.50)/0.50)
    return d1 + d2 + d4


def _print_row(o):
    failed = [k for k, (passed, _) in o['gates'].items() if not passed]
    tag = '全部通过' if not failed else '卡在 ' + ','.join(map(str, failed)) + ' 步'
    print(f"{o['num']} {o['t'][5:16]} {o['lg'][:4]:5s} "
          f"{o['home'][:8]}v{o['away'][:8]:8s} 平{o['pd']*100:4.1f}% "
          f"SP{o['jc_d']:4.2f} | {tag}")
    print('        ' + '；'.join(f"第{k}步 {o['gates'][k][1]}" for k in failed or o['gates']))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    fit = '--fit' in sys.argv
    if len(args) < 2:
        print(__doc__)
        sys.exit(1)
    with open(args[0], encoding='utf-8') as f:
        mk = json.load(f)['games']
    with open(args[1], encoding='utf-8') as f:
        jc = json.load(f)
    day = args[2] if len(args) > 2 else DAY_DEFAULT
    out = build(mk, jc, day)
    print(f"销售日 {day or '全部'} | 可评场次 {len(out)}")
    print("门槛(第70条): 1差≤0.08&亚盘≤0.25 2弱方≥28%&平≥26% "
          "3比值≥1.5&期望≥2.2 4主盘≤2.5&主盘大球P<0.50 5平赔未上调&≤5.00&初终一致或退盘")
    candidates = [o for o in out if o['candidate']]
    failed_rows = [o for o in out if not o['candidate']]
    print("\n=== 平局结构候选（须通过全部五步）===")
    if not candidates:
        print("无平局结构候选" if out else "无平局结构候选（无可评场次）")
    for o in candidates:
        _print_row(o)
    if failed_rows:
        print("\n=== 未通过诊断（不列入候选）===")
        for o in failed_rows:
            _print_row(o)

    if fit:
        print("\n=== 定价层核对（第 71 条，不改变候选结果）===")
        print("场次 去水平% 竞彩去水平% DC平% 竞彩平SP 去水公平赔 折价%")
        for o in out:
            if o['p_over25'] is None:
                print(f"{o['num']} 跳过拟合（缺少真实2.5线大球概率）")
                continue
            f = fit_lambda(o['ph'], o['pd'], o['pa'], o['p_over25'])
            if not f:
                continue
            print(f"{o['num']} {o['pd']*100:6.1f} {o['jp_d']*100:9.1f} "
                  f"{f[3]*100:5.1f} {o['jc_d']:8.2f} {o['fair']:9.2f} "
                  f"{(o['jc_d']/o['fair']-1)*100:+6.1f}")
        print("说明: 竞彩折价为负且 DC平%≈去水平% 时，市场已隐含低比分修正，不存在可捡的差。")

    print("\n只输出结构性筛选结果与证据链；不产出投注单、不串关、不下注。")


if __name__ == '__main__':
    main()
