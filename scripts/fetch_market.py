#!/usr/bin/env python3
"""betexplorer 市场锚抓取（固化版 v1，2026-12-07）
用法：
  1) 编辑本文件底部 GAMES：编号 -> (betexplorer路径, 标签, 是否抓亚盘)
  2) python3 fetch_market.py [输出json]
口径要点：
  - 只取表中位（median）1X2，不取最高/最低（第22条）
  - 亚盘抓 AH 标签页，取让球线与水位；行数<8 会自动重试3次
  - 失败原因会如实记录（12-07 更正）：此前记为"限流"并不准确——实测从未收到 429/403。真实失败是
    ①页面打开后会自行再跳转一次（同一地址），恰好在读表时跳转就报 "Execution context was destroyed" 或
    "Navigation ... is interrupted by another navigation"；②偶发 ERR_CONNECTION_RESET；③地址写错(404)。
    已改为：等页面加载完再读表、读表遇到跳转自动重读、记录 HTTP 状态码；只有 http=429/403 才算限流/被封。
  - 仍失败的场次直接放弃，不降级用竞彩价凑数（第33条）
  - 竞彩场次编号靠后3位对齐：GAMES 的 key 用 '009' 这种
"""
import asyncio, json, os, re, sys
from playwright.async_api import async_playwright

GAMES = {
 # 按竞彩销售日分组；用环境变量 JC_DAY 选日（如 JC_DAY=周二），默认取第一组。地址取自各联赛 fixtures 页
 '周二': {   # 12-08 周二 欧冠 9 场（/football/europe/champions-league/fixtures/）
  '001': ('/football/europe/champions-league/villarreal-sabah-fc/65G8Zrc4/', 'villarreal-sabah', True),
  '002': ('/football/europe/champions-league/viking-feyenoord/f3UMmZHE/', 'viking-feyenoord', True),
  '004': ('/football/europe/champions-league/as-roma-sporting-cp/0Irves6b/', 'as-roma-sporting-cp', True),
  '005': ('/football/europe/champions-league/bayern-munich-slavia-prague/zFs4TzdJ/', 'bayern-slavia', True),
  '006': ('/football/europe/champions-league/barcelona-manchester-city/Qmhi7GKs/', 'barcelona-man-city', True),
  '007': ('/football/europe/champions-league/napoli-club-brugge/ld6bmj4k/', 'napoli-club-brugge', True),
  '008': ('/football/europe/champions-league/aston-villa-psg/QsgOBBUG/', 'aston-villa-psg', True),
  '009': ('/football/europe/champions-league/aek-galatasaray/baJ0tiAl/', 'aek-galatasaray', True),
  '010': ('/football/europe/champions-league/manchester-united-rb-leipzig/tQRcsIxh/', 'man-utd-rb-leipzig', True),
 },
 '周三': {   # 12-09 周三 欧冠 7 场（/football/europe/champions-league/fixtures/）
  '002': ('/football/europe/champions-league/betis-como/KGUbPqH6/', 'betis-como', True),
  '004': ('/football/europe/champions-league/psv-atl-madrid/r3cy1fGb/', 'psv-atl-madrid', True),
  '005': ('/football/europe/champions-league/lask-linz-fenerbahce/zkKTRiee/', 'lask-fenerbahce', True),
  '006': ('/football/europe/champions-league/lens-bodo-glimt/hrpdDht2/', 'lens-bodo-glimt', True),
  '007': ('/football/europe/champions-league/vfb-stuttgart-lille/GIbYfjPs/', 'stuttgart-lille', True),
  '008': ('/football/europe/champions-league/liverpool-fc-porto/dpzlSWEc/', 'liverpool-porto', True),
  '009': ('/football/europe/champions-league/dortmund-inter/ADHdWrB7/', 'dortmund-inter', True),
 },
 '周一': {   # 12-07 周一 5 场
  '001': ('/football/italy/serie-a/venezia-sassuolo/YkqkMrvg/', 'venezia-sassuolo', True),
  '002': ('/football/italy/serie-a/fiorentina-cagliari/vXJqgpA6/', 'fiorentina-cagliari', True),
  '003': ('/football/france/ligue-2/rodez-reims/vyl5azAC/', 'rodez-reims', True),
  '004': ('/football/spain/laliga/sevilla-malaga/pIzQUm43/', 'sevilla-malaga', True),
  '005': ('/football/portugal/liga-portugal/alverca-moreirense/bysT1EgB/', 'alverca-moreirense', True),
 },
}

JS = """() => {
  const out=[];
  document.querySelectorAll('table tr').forEach(tr=>{
    const tds=[...tr.querySelectorAll('td,th')].map(c=>c.innerText.trim()).filter(x=>x!=='');
    if(tds.length>=3) out.push(tds.join('|'));
  });
  return out.slice(0,40);
}"""

async def settle(pg, ms=6000):
    """等页面自带的二次跳转结束：load 之后等到网络空闲（超时不算失败）"""
    try:
        await pg.wait_for_load_state('load', timeout=30000)
    except Exception:
        pass
    try:
        await pg.wait_for_timeout(1200)
        await pg.wait_for_load_state('networkidle', timeout=ms)
    except Exception:
        pass
    await pg.wait_for_timeout(800)

async def safe_eval(pg, tries=4):
    """读表；若正好撞上页面自身跳转（Execution context destroyed）则等跳转结束再读"""
    for i in range(tries):
        try:
            return await pg.evaluate(JS)
        except Exception as e:
            if 'Execution context was destroyed' not in str(e) and 'navigation' not in str(e).lower():
                raise
            await settle(pg)
    return []

JS_ALL = """() => {
  const out=[];
  document.querySelectorAll('table tr').forEach(tr=>{
    const tds=[...tr.querySelectorAll('td,th')].map(c=>c.innerText.trim().replace(/\\s+/g,' ')).filter(x=>x!=='');
    if(tds.length>=3) out.push(tds.join('|'));
  });
  return out;
}"""
OU_RE = re.compile(r'^[^|]+\|(\d+(?:\.\d+)?)\|(\d+\.\d+)(?:\|(\d+\.\d+))?$')


def ou_tables(rows):
    """大小球表：每条盘口线一张小表，行=公司|线|大|小（缺一侧时只有 3 段）。返回 线 -> [(大,小,公司)]"""
    by_line = {}
    for r in rows or []:
        m = OU_RE.match(r)
        if m:
            ln = float(m.group(1))
            o = float(m.group(2)) if m.group(2) else None
            u = float(m.group(3)) if m.group(3) else None
            if o and u:
                by_line.setdefault(ln, []).append((o, u, r.split('|')[0]))
    return by_line


AH_RE = re.compile(r'^([^|]+)\|(-?[\d.]+)(?:, *(-?[\d.]+))?\|([\d.]+)\|([\d.]+)$')


def ah_probs(rows):
    """亚盘各盘口 -> 客队受让覆盖概率（半赢按半注，按比例去水）。盘口按主队盘口文字归组，取家数最多的主流盘口及其相邻盘口"""
    by_line = {}
    for r in rows or []:
        m = AH_RE.match(r)
        if not m:
            continue
        co, l1, l2, hw, aw = m.group(1), float(m.group(2)), m.group(3), float(m.group(4)), float(m.group(5))
        ln = (l1 + float(l2)) / 2 if l2 else l1
        if min(hw, aw) <= 1.0:
            continue
        ph, pa = 1 / hw, 1 / aw
        by_line.setdefault(f"{ln:g}", []).append((pa / (ph + pa), co))
    out = {}
    for ln, lst in by_line.items():
        if len(lst) < 3:
            continue
        ex = [c for c, co in lst if co.startswith('Betfair Exchange')]
        cs = sorted(c for c, co in lst if not co.startswith('Betfair Exchange'))
        out[ln] = {"away_cover": cs[len(cs) // 2], "n": len(cs), "ex_away_cover": ex[0] if ex else None}
    return out


def ou_probs(by_line):
    """各线去水后的大球概率（按比例去水；半赢盘口线按整线号记录，反解 λ 时再用覆盖公式）"""
    out = {}
    for ln, lst in by_line.items():
        if len(lst) < 3:
            continue
        ps = []
        for o, u, _ in lst:
            po, pu = 1 / o, 1 / u
            ps.append(po / (po + pu))
        ps.sort()
        ex = [x for x in lst if x[2].startswith('Betfair Exchange')]
        out[f"{ln:g}"] = {"p_over": ps[len(ps) // 2], "n": len(ps),
                          "ex_p_over": (lambda o, u: (1 / o) / (1 / o + 1 / u))(ex[0][0], ex[0][1]) if ex else None}
    # 合理性校验：真实大小球表至少 5 条线，且大球概率随线升高而下降；否则视为没切到表（12-07 003 补抓时误读到其它表格）
    # 12-09 修正：此前只要有一条线不单调就整表作废。实际触发它的是 6.5 球以上的高线（家数少、水位极端），
    # 例如 12-09 008 利物浦v波尔图 7.5 线 p_over 0.066 高于 7.25 线的 0.024，整张 28 线的表被丢掉；
    # 12-08 晚 006/007/010 三场"读不到大小球"也是这个原因，不是标签没切换。
    # 现改为只丢弃不单调的那条线（高线本就不参与梯子差分，见第 46 条），保留的线不足 5 条才算没读到表
    ks = sorted(out, key=float)
    kept, dropped = [], []
    for k in ks:
        if kept and out[k]["p_over"] > out[kept[-1]]["p_over"] + 0.02:   # 后一条线反而更高 → 异常
            dropped.append(k)
            continue
        kept.append(k)
    for k in dropped:
        out.pop(k)
    if len(kept) < 5:
        return {}
    return out


async def scrape(pg, path, want_ah):
    data = {}
    for attempt in range(3):
        try:
            resp = await pg.goto('https://www.betexplorer.com' + path, timeout=90000, wait_until='domcontentloaded')
            status = resp.status if resp else None
            if status is not None and status >= 400:
                data = {'err': f'HTTP {status}', 'http': status}
                if status in (404, 410):      # 地址错，重试无意义
                    return data
                await pg.wait_for_timeout(4000 * (attempt + 1))
                continue
            try:
                await pg.click('#ageYes', timeout=2500)
            except Exception:
                pass
            await settle(pg)
            try:   # 赔率组件晚于页面加载出现（12-07 003：只读到积分榜），等它出现再读表
                await pg.locator('.oddsComparison__li').first.wait_for(state='attached', timeout=20000)
            except Exception:
                pass
            data = {}
            data['1x2'] = await safe_eval(pg)
            # 大小球：先于亚盘抓（读完 1X2 时赔率组件已加载，标签一定在）。
            # 必须点桌面版标签 .oddsComparison__li（手机版 tabsLiMobile 的 JS click 不切换表格），
            # 切换后表格按滚动懒加载，需滚到底若干次再读（12-03 首次抓通，12-07 复现并固化）
            async def read_tab(label, n_scroll):
                """点桌面版标签并读表，最多试 3 次，第 2 次起先切回 1X2 再切过去。
                注：12-08 晚多次出现的"未解析到大小球行"经 12-09 排查，原因是 ou_probs 的单调性检查把含高线异常的整表作废，
                不是标签没切换（已改为只丢异常线）；这里的重试保留，用于应对真正的懒加载未读完"""
                last = '未解析到行'
                for t in range(3):
                    try:
                        if t:
                            try:
                                await pg.locator('.oddsComparison__li').filter(has_text='1X2').first.click(timeout=8000)
                                await settle(pg, 1500)
                            except Exception:
                                pass
                        loc = pg.locator('.oddsComparison__li').filter(has_text=label).first
                        await loc.wait_for(state='attached', timeout=15000)
                        await loc.scroll_into_view_if_needed(timeout=8000)
                        await loc.click(timeout=8000)
                        await settle(pg, 3500)
                        for _ in range(n_scroll + 4 * t):
                            await pg.evaluate('window.scrollTo(0, document.body.scrollHeight)')
                            await pg.wait_for_timeout(900)
                        rows = await pg.evaluate(JS_ALL)
                        if label == 'O/U':
                            out = ou_probs(ou_tables(rows))
                        else:
                            out = ah_probs([r for r in rows if re.match(r'^[^|]+\|-?[\d.]+(, *-?[\d.]+)?\|[\d.]+\|[\d.]+$', r)])
                        if out:
                            return out, None
                    except Exception as e:
                        last = str(e)[:100]
                    await pg.wait_for_timeout(2500)
                return {}, last
            data['ou'], data['ou_err'] = await read_tab('O/U', 6)
            if want_ah:
                # 亚盘：同样点桌面版标签、滚动加载后读全部小表；行=公司|主队盘口(负=主让)|主水|客水，四分之一盘写作 "-1, -1.5"
                data['ah_probs'], data['ah_err'] = await read_tab('AH', 8)
            if len(data.get('1x2', [])) > 8:
                return data
            data['err'] = data.get('err') or f"行数不足({len(data.get('1x2', []))})"
        except Exception as e:
            data = {'err': str(e)[:120]}
        await pg.wait_for_timeout(3000 * (attempt + 1))
    return data

def medians(rows):
    H, D, A = [], [], []
    for r in rows or []:
        p = r.split('|')
        if len(p) == 4:
            try:
                H.append(float(p[1])); D.append(float(p[2])); A.append(float(p[3]))
            except ValueError:
                pass
    if not H:
        return None
    med = lambda x: sorted(x)[len(x) // 2]
    return {'h': med(H), 'd': med(D), 'a': med(A), 'n': len(H)}

async def main():
    if not GAMES:
        print('请先在脚本底部 GAMES 里填入当天场次路径'); return
    day = os.environ.get('JC_DAY') or next(iter(GAMES))      # 选销售日：JC_DAY=周二 python3 fetch_market.py ...
    games = GAMES[day]
    print(f'销售日 {day}，共 {len(games)} 场')
    out_path = sys.argv[1] if len(sys.argv) > 1 else '/tmp/market_today.json'
    only = sys.argv[2:]          # 可选：只抓指定场次，如 python3 fetch_market.py out.json 003
    res = json.load(open(out_path)) if (only and os.path.exists(out_path)) else {}
    async with async_playwright() as p:
        b = await p.chromium.launch(headless=True, args=['--no-sandbox'])
        ctx = await b.new_context(locale='en-US', user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')
        pg = await ctx.new_page()
        for no, (path, tag, want_ah) in games.items():
            if only and no not in only:
                continue
            if no != list(games)[0]:
                await pg.wait_for_timeout(2000)      # 场次之间留间隔，避免连发请求
            data = await scrape(pg, path, want_ah)
            data['median'] = medians(data.get('1x2'))
            res[no] = data
            m = data.get('median')
            ex = [r for r in data.get('1x2', []) if r.startswith('Betfair Exchange|')]
            print(no, tag, f"中位 {m['h']}/{m['d']}/{m['a']} (n={m['n']}) 交易所 {ex[0].split('|')[1:] if ex else '-'}" if m
                  else f"失败 {data.get('err')}", flush=True)
            print("   亚盘(客受让覆盖): " + (" ".join(f"主让{k}:{v['away_cover']:.3f}(n{v['n']}{',交'+format(v['ex_away_cover'],'.3f') if v['ex_away_cover'] else ''})" for k, v in sorted(data.get('ah_probs', {}).items(), key=lambda kv: float(kv[0]))) if data.get('ah_probs') else f"失败 {data.get('ah_err')}"), flush=True)
            print("   大小球(中位P大): " + (" ".join(f"{k}:{v['p_over']:.3f}" for k, v in sorted(data.get('ou', {}).items(), key=lambda kv: float(kv[0]))) if data.get('ou') else f"失败 {data.get('ou_err')}"), flush=True)
            json.dump(res, open(out_path, 'w'))
        await b.close()
    print(f'已保存 {out_path}')

if __name__ == '__main__':
    asyncio.run(main())
