#!/usr/bin/env python3
"""mygoal.top 竞彩接口（2026-12-09 接入；用户指定竞彩数据首选此站，500 彩票网停止抓取）
来源：
  GET https://mygoal.top/api/calc/matches            竞彩官方计算器镜像：胜平负/让球/总进球/比分/半全场（由 fetch_jc.py 负责落盘）
  GET https://mygoal.top/api/matches[?date=销售日]    竞彩支持率 + B**365 亚盘/大小球（初盘、当前盘）+ 赛果（全场、半场）
用法：
  python3 fetch_mygoal.py [销售日] [out.json]            # 不给销售日=当日；默认存 /tmp/mygoal_<销售日>.json
  python3 fetch_mygoal.py check <足彩网json> [销售日]      # B**365 当前盘与足彩网多家中位交叉核对（亚盘盘口、大小球线、λ）
  python3 fetch_mygoal.py results <销售日>               # 该销售日完场赛果（全场+半场比分），赛果备援源之一
口径：
  - 支持率来自该站收录的体彩计算器数据（vipc），整数百分比，带抓取时间；只有胜平负和让球两项有
  - 亚盘、大小球只有 B**365 一家、各一条线。单线也能反推 λ，但只作交叉核对，不作主口径
    （主口径仍是足彩网 16 家中位 / betexplorer 梯子，见 SKILL 第 53 条）
  - 本接口没有欧赔中位，不能替代 scan_day.py 的第一个参数（市场锚）
  - 盘口是中文文字（平手、平/半、半球、一/球半、受平/半…），换算规则见 hcap()
"""
import json, os, sys, time, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ev_from_500 import fit_lambda          # 复用已校验的 λ 最小二乘拟合（空表返回 None）

BASE = "https://mygoal.top"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def get(path, timeout=25):
    req = urllib.request.Request(BASE + path, headers={"User-Agent": UA, "Accept": "application/json", "Referer": BASE + "/calculator"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = json.loads(r.read().decode())
    if not body.get("success"):
        raise RuntimeError(f"接口返回失败：{str(body)[:160]}")
    return body


def hcap(s):
    """中文盘口文字 → 数值，主让为正、主受让为负。平手=0，平/半=0.25，半/一=0.75，一/球半=1.25，两半=2.5，受平/半=-0.25"""
    s = (s or "").strip()
    if not s:
        return None
    neg = s.startswith("受")
    if neg:
        s = s[1:]
    if s == "平手":
        return 0.0
    digit = {"一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6}

    def one(x):
        if x == "平":
            return 0.0
        if x in ("半", "半球"):
            return 0.5
        if x == "球半":
            return 1.5
        n = digit[x[0]]
        return n + 0.5 if x.endswith("半") else n

    if "/" in s:                                   # 平/半、半/一、一/球半：两段各算再取中点
        a, b = s.split("/")
        v = (one(a) + one(b)) / 2
    else:
        v = one(s)
    return -v if neg else v


def p_over(over, under):
    """大小球水位 → 去水后的大球概率"""
    try:
        io, iu = 1 / float(over), 1 / float(under)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return io / (io + iu)


def load(date=None):
    rows = get("/api/matches" + (f"?date={date}" if date else ""))["data"]
    if not rows:
        raise RuntimeError("接口返回 0 场")
    time.sleep(1)                                 # 两次请求之间留间隔
    calc = {}
    try:
        for m in get("/api/calc/matches")["data"]:
            calc[m["num"]] = m
    except Exception as e:
        print(f"[提示] 计算器镜像未取到（{str(e)[:100]}），本场次表不显示总进球")
    return rows, calc


def f(x, nd=2):
    return "-" if x in (None, "") else f"{float(x):.{nd}f}"


def show(date=None, out=None):
    rows, calc = load(date)
    day = rows[0]["owner_date"]
    out = out or f"/tmp/mygoal_{day}.json"
    json.dump({"source": "mygoal.top/api/matches", "owner_date": day, "data": rows}, open(out, "w"), ensure_ascii=False)
    print(f"销售日 {day}，共 {len(rows)} 场（已存 {out}）")
    for m in rows:
        br = (m.get("betting_ratio") or {}).get("ordinary") or {}
        bh = (m.get("betting_ratio") or {}).get("handicap") or {}
        at = (m.get("betting_ratio") or {}).get("fetched_at", "")[11:16]
        sup = lambda d, k: "/".join(str(int(d[k])) for k in k) if d and all(d.get(k) is not None for k in k) else "-"
        print(f"\n{m['match_number']} {m['match_time']} {m['league']} {m['home_team']} v {m['away_team']}  {m['status_text']}"
              + (f" {m['home_score']}:{m['away_score']}" if m["status_text"] == "完场" else ""))
        print(f"   胜平负 {f(m.get('euro_current_win'))}/{f(m.get('euro_current_draw'))}/{f(m.get('euro_current_lose'))}"
              f"   支持率 主/平/客 {sup(br, ('home_support_rate', 'draw_support_rate', 'away_support_rate'))}（{at} 取）")
        gl = m.get("hi_handicap_value") or ""
        print(f"   让球({gl}) {f(m.get('hi_current_home_odds'))}/{f(m.get('hi_current_draw_odds'))}/{f(m.get('hi_current_away_odds'))}"
              f"   支持率 主/平/客 {sup(bh, ('home_support_rate', 'draw_support_rate', 'away_support_rate'))}")
        c = calc.get(m["match_number"])
        if c:
            g = c["goals"]
            print("   总进球 " + " ".join(f"{k}:{g.get(k, '-')}" for k in ("0", "1", "2", "3", "4", "5", "6", "7+")))
        po = p_over(m.get("ou_current_over_odds"), m.get("ou_current_under_odds"))
        lam = fit_lambda({m["ou_current_total"]: {"p_over": po}}) if (po and m.get("ou_current_total")) else None
        print(f"   B**365 亚盘 {m.get('asian_current_handicap')}（初 {m.get('asian_initial_handicap')}）{f(m.get('asian_current_home_odds'))}/{f(m.get('asian_current_away_odds'))} {m.get('asian_movement_label') or ''}"
              f" | 大小 {f(m.get('ou_current_total'))} 大{f(m.get('ou_current_over_odds'))}/小{f(m.get('ou_current_under_odds'))}"
              f"（初 {f(m.get('ou_initial_total'))} {f(m.get('ou_initial_over_odds'))}/{f(m.get('ou_initial_under_odds'))}）"
              + (f" | 大球概率 {po:.3f} 单线反推 λ≈{lam}" if (po and lam) else ""))
        if m["status_text"] == "完场":
            print(f"   半场比分 {m['home_half_score']}:{m['away_half_score']}")


def check(zpath, date=None):
    """与足彩网多家中位逐场比对：亚盘盘口、大小球同线的大球概率、λ（两边都是主让为正）"""
    zz = json.load(open(zpath))["games"]
    rows, _ = load(date)
    n = same = 0
    for m in rows:
        g = zz.get(m["match_number"])
        if not g:
            print(f"{m['match_number']} 足彩网文件里没有这场，跳过")
            continue
        n += 1
        bl = hcap(m["asian_current_handicap"])
        zl = (g.get("yazhi") or {}).get("line")
        po = p_over(m.get("ou_current_over_odds"), m.get("ou_current_under_odds"))
        bt = m.get("ou_current_total")
        zo = g.get("daxiao") or {}
        zsame = next((v for k, v in zo.items() if abs(float(k) - float(bt)) < 1e-9), None)
        lz = fit_lambda(zo)
        lb = fit_lambda({bt: {"p_over": po}}) if (po and bt) else None
        ok = bl is not None and zl is not None and abs(bl - zl) < 1e-9
        same += ok
        ou_txt = f"足彩网同线 {zsame['p_over']:.3f}" if zsame else f"足彩网无此线 {sorted(zo, key=float)}"
        print(f"{m['match_number']} {m['home_team']}v{m['away_team']} | 亚盘 B**365 {bl:+} / 足彩网主让 {zl} {'一致' if ok else '【不一致】'}"
              f" | 大小球 B**365 {bt} 大球 {f(po, 3)}，{ou_txt}")
        print(f"     λ：足彩网 {lz} / B**365 单线 {lb}")
    print(f"\n亚盘盘口一致 {same}/{n} 场")


def results(date):
    rows, _ = load(date)
    done = [m for m in rows if m["status_text"] == "完场"]
    print(f"销售日 {date}：共 {len(rows)} 场，完场 {len(done)} 场")
    for m in rows:
        if m["status_text"] == "完场":
            print(f"{m['match_number']} {m['match_time']} {m['league']} {m['home_team']} {m['home_score']}:{m['away_score']} {m['away_team']}"
                  f"（半场 {m['home_half_score']}:{m['away_half_score']}）")
        else:
            print(f"{m['match_number']} {m['match_time']} {m['home_team']} v {m['away_team']} 未完场（{m['status_text']}）")


def main():
    a = sys.argv[1:]
    try:
        if not a:
            show()
        elif a[0] == "check":
            check(a[1], a[2] if len(a) > 2 else None)
        elif a[0] == "results":
            results(a[1])
        else:
            show(a[0], a[1] if len(a) > 1 else None)
    except Exception as e:
        raise SystemExit(f"[失败] {str(e)[:200]}")


if __name__ == "__main__":
    main()
