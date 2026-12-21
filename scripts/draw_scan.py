#!/usr/bin/env python3
"""平局五步结构筛选（规则库第 70 条 / draw-playbook.md §1）。

用法:
    python3 draw_scan.py <市场json> <竞彩json> [周日] [--previous 上次市场.json --previous-jc 上次竞彩.json] [--fit]

输入与每日流程一致:
    python3 fetch_jc.py had,hhad,ttg,crs,hafu /tmp/jc.json
    python3 fetch_zgzcw.py /tmp/market.json /tmp/jc.json

五步筛选和第 88、91 条复查分开输出。加 --fit 才跑
Dixon-Coles 定价层核对（网格搜索较慢，第 71 条）。
脚本只输出结构性筛选结果与证据链，不产出投注单、不串关、不下注。
"""
import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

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


def same_match(game, prior):
    if not prior:
        return False
    if game.get("fid") and prior.get("fid") and str(game["fid"]) != str(prior["fid"]):
        return False
    return all(game.get(k) and game[k] == prior.get(k) for k in ("home", "away", "time"))


def check_order(current, previous):
    if previous.get("source") != current.get("source"):
        raise ValueError("两次快照的市场来源不一致")
    now, then = current.get("fetched_at"), previous.get("fetched_at")
    if now and then:
        try:
            if datetime.fromisoformat(then) >= datetime.fromisoformat(now):
                raise ValueError("上次快照须早于本次")
        except TypeError as error:
            raise ValueError("两次取数时间的时区格式不一致") from error
        print(f"快照 {then} → {now}")
    else:
        print("旧快照缺取数时间，按传入顺序对照，请核对时间")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _snapshot_time(text):
    """无时区的官方更新时间按北京时间解释。"""
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone(timedelta(hours=8)))


def add_snapshot_args(parser):
    parser.add_argument("--previous", type=Path, help="同源上次市场快照")
    parser.add_argument("--previous-jc", type=Path, help="对应上次的竞彩快照，用于核对候选变化")


def previous_snapshot(args, market):
    if not args.previous:
        if args.previous_jc:
            raise ValueError("--previous-jc 须配合 --previous")
        return {}, {}
    previous = load(args.previous)
    check_order(market, previous)
    games = previous["games"]
    if not args.previous_jc:
        print("缺上次竞彩快照，不判断上次是否通过五步")
        return games, {}
    previous_jc = load(args.previous_jc)
    update = previous_jc["value"].get("lastUpdateTime")
    if update and previous.get("fetched_at"):
        if _snapshot_time(update) > _snapshot_time(previous["fetched_at"]):
            print("上次竞彩更新时间晚于市场取数，请核实两份快照是否配套")
    old_rows = build(games, previous_jc, args.day)
    return games, {r["num"]: r for r in old_rows}


def review_points(game, prior=None, row=None, prior_row=None):
    """第 88、91 条。复查项只说明需复核的问题，不能改写五步结果或概率。"""
    if not same_match(game, prior):
        prior, prior_row = {}, None
    ah, old = game.get("yazhi") or {}, prior.get("yazhi") or {}
    line, last = number(ah.get("line")), number(old.get("line"))
    opening = number(game.get("first_ah_line"))
    points = {}
    retreats = [f"{name}{'主让' if start > 0 else '客让'}{abs(start):g}→{abs(line):g}"
                for name, start in (("初盘", opening), ("上次", last))
                if line_change(start, line) == "退盘"]
    if retreats:
        points["退盘"] = ("、".join(retreats) + "，分查平局、受让方直接赢球的条件，"
                         "核对退盘后同线水位和正式首发，未核实的标明")

    # 最近两次必须同线。平手没有受让方，客让时交换胜赔和水位的读取方向。
    if line and line == last:
        side, index, water, label = ("h", 0, "aw", "主") if line > 0 else ("a", 2, "hw", "客")
        first = game.get("first_1x2") or []
        start = number(first[index]) if len(first) == 3 else None
        before, now = (number((g.get("ouzhi") or {}).get(side)) for g in (prior, game))
        old_water, new_water = number(old.get(water)), number(ah.get(water))
        if (None not in (start, before, now, old_water, new_water)
                and 1 < start < before < now and old_water > new_water > 0):
            points["冷胜"] = (f"{label}胜赔{start:g}→{before:g}→{now:g}，"
                              f"受让方水位{old_water:g}→{new_water:g}，另查受让方直接赢球的条件")

    if prior_row and prior_row["candidate"] and row and not row["candidate"]:
        prev, cur = prior_row["pd"], row["pd"]
        failed = "、".join(str(k) for k, (ok, _) in row["gates"].items() if not ok)
        points["落选"] = (f"上次五步通过，本次未过第{failed}步，"
                          f"平局去水{prev:.1%}→{cur:.1%}（{(cur-prev)*100:+.2f}个百分点）")
    return points


def match_review(num, game, rows, previous, old_rows, compare_gates):
    """两个入口共用相同的缺数与跨场检查，数据缺失不当作候选落选。"""
    if not game:
        return {"缺数": "缺本场市场数据，核实对阵与时间，已开赛场次保留原稿"}
    prior = previous.get(num)
    points = review_points(game, prior, rows.get(num), old_rows.get(num))
    if num not in rows:
        points["缺数"] = "本次五步无法核对，检查竞彩场次、开球时间和报价"
    elif compare_gates and same_match(game, prior) and num not in old_rows:
        points["缺数"] = "上次五步无法核对，检查上次竞彩快照，不推断落选"
    return points


def outcome_split(game):
    """按胜平负市场列出两队中胜率较低一方的两种不败结果。"""
    oz = game.get("ouzhi") or {}
    ph, pd, pa = (number(oz.get(k)) for k in ("p_h", "p_d", "p_a"))
    if (not all(p is not None and 0 < p < 1 for p in (ph, pd, pa))
            or not math.isclose(ph + pd + pa, 1, abs_tol=.001)):
        return "胜平负去水数据不足，不能拆分不败"
    if ph == pa:
        return f"主胜、客胜各{ph:.1%}，平局{pd:.1%}，不区分强弱"
    side, weak = ("主", ph) if ph < pa else ("客", pa)
    return f"市场去水 {side}队不败{weak+pd:.1%}，其中平局{pd:.1%}、{side}胜{weak:.1%}"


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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("market", type=Path)
    parser.add_argument("jc", type=Path)
    parser.add_argument("day", nargs="?", default=DAY_DEFAULT)
    parser.add_argument("--fit", action="store_true", help="追加 Dixon-Coles 定价核对")
    add_snapshot_args(parser)
    args = parser.parse_args()
    try:
        market, jc, day = load(args.market), load(args.jc), args.day
        mk = market["games"]
        previous, old_rows = previous_snapshot(args, market)
        out = build(mk, jc, day)
    except (ValueError, OSError, KeyError) as error:
        parser.error(str(error))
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

    print("\n=== 赛前复查（不改变五步结果）===")
    rows = {o["num"]: o for o in out}
    count = 0
    for num, game in mk.items():
        if day and not num.startswith(day):
            continue
        points = match_review(num, game, rows, previous, old_rows, args.previous_jc)
        if points:
            count += 1
            print(f"{num} {game['home']} vs {game['away']}  {outcome_split(game)}")
            for key, detail in points.items():
                print(f"  {key}  {detail}")
    if not count:
        print("现有数据未触发复查")
    if not args.previous:
        print("缺上次快照，未检查连续升赔与候选落选")

    if args.fit:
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

    print("\n仅输出筛选和复查依据，复查不计预测命中。")


if __name__ == '__main__':
    main()
