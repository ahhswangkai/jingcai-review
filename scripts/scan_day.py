import json, sys, math
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))   # 仓库放到别处也能 import 同目录的 ev_from_500
from ev_from_500 import cover_over, pois_tot, fit_model, fit_lambda
from settle import goal_line
mk=json.load(open(sys.argv[1]))["games"]
be=json.load(open(sys.argv[2])) if len(sys.argv)>2 and sys.argv[2] not in ("-","") else {}   # "-" = 不用 betexplorer（第55条）
jc=json.load(open(sys.argv[3]))
day=sys.argv[4] if len(sys.argv)>4 else None          # 可选：销售日，如 周二
rows=[m for d in jc["value"]["matchInfoList"] for m in d["subMatchList"] if (not day or m["matchNumStr"].startswith(day))]
def devig(h,d,a):
    h,d,a=map(float,(h,d,a)); i=[1/h,1/d,1/a]; s=sum(i); return {"p_h":i[0]/s,"p_d":i[1]/s,"p_a":i[2]/s}
def devig_shin(h,d,a):
    # Shin(1993) 去水：考虑内幕交易集中在热门一侧，热门概率略高于比例法
    q=[1/float(h),1/float(d),1/float(a)]; B=sum(q)
    def probs(z): return [((z*z+4*(1-z)*x*x/B)**0.5-z)/(2*(1-z)) for x in q]
    lo,hi=1e-9,0.5
    for _ in range(80):
        mid=(lo+hi)/2
        if sum(probs(mid))>1: lo=mid
        else: hi=mid
    p=probs(lo); return {"p_h":p[0],"p_d":p[1],"p_a":p[2]}
def fit_ou(ou):
    # 空表时误差恒为 0，会返回网格最小值 0.5（12-08 实测：周二009 的 BE 大小球表为空 → λ 被算成 0.5）→ 无可用盘口线返回 None
    ou={k:v for k,v in (ou or {}).items() if v.get("p_over")}
    if not ou: return (None,None)
    best=None
    for l10 in range(5,61):
        lam=l10/10; p=pois_tot(lam)
        err=sum((cover_over(float(k),p)-v["p_over"])**2 for k,v in ou.items())
        if best is None or err<best[1]: best=(lam,err)
    return best
ev=lambda p,o:(p*float(o)-1)*100
CAL={(2,2):1.30,(1,1):1.12,(0,2):1.10}
ALL=[]
for m in rows:
    no=m["matchNumStr"][-3:]; g=mk.get(no) or mk.get(m["matchNumStr"]); b=be.get(no) or {}
    if not g:
        print(f"\n==== {m['matchNumStr']} 缺数据（主源=无），跳过"); continue
    if not {k:v for k,v in ((b or {}).get("ou") or {}).items() if v.get("p_over")} and not {k:v for k,v in ((g.get("daxiao") or {})).items() if v.get("p_over")}:
        print(f"\n==== {m['matchNumStr']} 两个来源都没有大小球数据，跳过"); continue
    x5=devig(g["ouzhi"]["h"],g["ouzhi"]["d"],g["ouzhi"]["a"]); xb=devig(b["median"]["h"],b["median"]["d"],b["median"]["a"]) if b.get("median") else None
    ex5=g.get("exchange"); exb=[r.split('|')[1:4] for r in (b.get("1x2") or []) if r.startswith('Betfair Exchange|')]
    x5e=devig(*ex5) if ex5 else None; xbe=devig(*exb[0]) if exb else None
    a5=g.get("yazhi"); ou5=g.get("daxiao") or {}; oub=b.get("ou") or {}; ahb=b.get("ah_probs") or {}
    notes=[]
    if not ou5 and oub:      # 第一来源没有大小球（主源抓空 / 该源无大小球）→ λ 改用 BE，不能拿空表去拟合
        ou5=oub; notes.append("第一来源无大小球，其 λ 改用 BE 大小球")
    if not a5:
        notes.append("第一来源无亚盘，改用 BE 主流盘口")
    if not a5 and not ahb:
        print(f"\n==== {m['matchNumStr']} 缺亚盘数据，跳过"); continue
    # BE 亚盘页是"每家公司 × 全部盘口"的梯子，各线行数 n 不代表家数；主流盘口=水位最接近对开的那条线（客方覆盖概率最接近 0.5）
    # 方向校验：主源为主让而 BE 梯子没有任何负盘（或反之），说明 BE 读到的不是亚盘表（如 007 读成大小球表）→ BE 亚盘作废
    if ahb and a5 and ((a5["line"] > 0 and not any(float(k) < 0 for k in ahb)) or (a5["line"] < 0 and not any(float(k) > 0 for k in ahb))):
        print("   [注] BE 亚盘表方向异常（疑读成大小球表），改用主源亚指"); ahb = {}
    def pick(key):
        # 取覆盖概率 0.5 两侧相邻的两条线：均为非整数线时线性插值求"对开"有效盘口；含整数线（走盘被剔除，概率口径不同）则只取最近的一条线
        c=sorted((float(k),v[key]) for k,v in ahb.items() if v.get(key) is not None)
        if not c: return None
        lo=[x for x in c if x[1] < 0.5]; hi=[x for x in c if x[1] >= 0.5]
        if not lo: return f"{c[0][0]:g}"
        if not hi: return f"{c[-1][0]:g}"
        (l1,c1),(l2,c2)=max(lo,key=lambda x:x[1]),min(hi,key=lambda x:x[1])
        if l1==int(l1) or l2==int(l2):
            return f"{(l1 if abs(c1-0.5)<=abs(c2-0.5) else l2):g}"
        return f"{l1+(0.5-c1)/(c2-c1)*(l2-l1):.3f}"
    mainbe=None
    if ahb:
        k=pick("away_cover"); ke=pick("ex_away_cover")
        mainbe=(k,{"line":-float(k),"away_cover":0.5}, {"line":-float(ke),"away_cover":0.5} if ke else None)
    oube_ex={k:{"p_over":v["ex_p_over"]} for k,v in oub.items() if v.get("ex_p_over")}
    a_base=a5 if (a5 and a5.get("n",0)>=3) else (mainbe[1] if mainbe else a5)
    variants=[("主源中位",x5,a_base,ou5)]
    if xb: variants.append(("BE中位",xb,mainbe[1] if mainbe else a_base,oub))
    if x5e: variants.append(("主源交易所",x5e,(mainbe[2] or mainbe[1]) if mainbe else a_base,oube_ex if len(oube_ex)>=8 else oub))
    if xbe: variants.append(("BE交易所",xbe,(mainbe[2] or mainbe[1]) if mainbe else a_base,oube_ex if len(oube_ex)>=8 else oub))
    if not b and a_base:   # 第55条：无 betexplorer 时用盘口线 ±0.25 球做敏感性，代替独立口径给出区间
        variants.append(("主源中位(Shin去水)", devig_shin(g["ouzhi"]["h"],g["ouzhi"]["d"],g["ouzhi"]["a"]), a_base, ou5))
        for dv,nm in ((-0.25,"主源-0.25球"),(0.25,"主源+0.25球")):
            variants.append((nm,x5,{"line":a_base["line"]+dv,"away_cover":a_base.get("away_cover",0.5)},ou5))
    lam5=fit_lambda(ou5); lamb=fit_ou(oub) if oub else (None,None)
    a_desc=(f"主源:{a5['line']} 客覆盖{a5['away_cover']:.3f}(n{a5['n']})" if a5 else "主源:无")
    bem=(f"{b['median']['h']}/{b['median']['d']}/{b['median']['a']}" if b.get("median") else "未用")
    print(f"\n==== {m['matchNumStr']} {g['home']}v{g['away']} {g['time'][6:]} | λ总 主源={lam5} BE={lamb[0]} | 1X2 主源中位 {g['ouzhi']['h']}/{g['ouzhi']['d']}/{g['ouzhi']['a']} BE中位 {bem} 交易所 {ex5} / {exb[0] if exb else None} | 亚指主让 {a_desc}  BE{'主让' if mainbe and mainbe[0].startswith('-') else '主受让'}{abs(float(mainbe[0])) if mainbe else '-'}(对开插值) 交易所{'主让' if mainbe and mainbe[2] and mainbe[2]['line']>0 else ('主受让' if mainbe and mainbe[2] else '')}{abs(mainbe[2]['line']) if mainbe and mainbe[2] else '-'}" + ("" if b else " ｜[注] 未用 betexplorer（第55条），区间为盘口线±0.25球敏感性"))
    had,hh,ttg,crs=m.get("had") or {},m.get("hhad") or {},m.get("ttg") or {},m.get("crs") or {}
    gl=goal_line(hh.get("goalLine"))
    res={}; info=[]
    for name,x,a,o in variants:
        lh,la,ph,pa,dist,nmax,err=fit_model(x,a,o)
        P=lambda cond: sum(dist[k+nmax] for k in range(-nmax,nmax+1) if cond(k))
        res.setdefault("主胜",[]).append(x["p_h"]); res.setdefault("平",[]).append(x["p_d"]); res.setdefault("客胜",[]).append(x["p_a"])
        z=x["p_d"]+x["p_a"]; y=P(lambda k:k==1)
        if gl is not None:
            res.setdefault("让胜",[]).append(P(lambda k:k+gl>0))
            res.setdefault("让平",[]).append(P(lambda k:k+gl==0))
            res.setdefault("让负",[]).append(P(lambda k:k+gl<0))
        if gl==-1: res["让负"].append(z)          # 纯1X2口径：主不胜
        if gl==1: res["让胜"].append(x["p_h"]+x["p_d"])   # 让+1：让胜=主不败（纯1X2口径）
        res.setdefault("_mat",[]).append({(i,j):ph[i]*pa[j]*CAL.get((i,j),1.0) for i in range(8) for j in range(8)})
        info.append(f"{name}:λ主{lh}/λ客{la}")
    rng=lambda l:(min(l),max(l))
    r2=lambda k,o:f"{rng(res[k])[0]*float(o)*100-100:+.1f}%~{rng(res[k])[1]*float(o)*100-100:+.1f}%"
    print("   胜平负 " + (" | ".join(f"{k}@{had.get(c)} {r2(k,had.get(c))}" for k,c in (("主胜","h"),("平","d"),("客胜","a")) if had.get(c)) or "（本场未开胜平负）"))
    if gl is None:
        print("   竞彩让球数缺失或无效，待核，跳过让球定价")
    else:
        underdog = g["home"] if gl > 0 else g["away"]
        lower = "让胜" if gl > 0 else "让负"
        print(f"   竞彩让球{gl:+d}（下盘 {underdog}，{lower}） " + " | ".join(f"{k}@{hh.get(c)} {r2(k,hh.get(c))}" for k,c in (("让胜","h"),("让平","d"),("让负","a")) if hh.get(c)))
    e={}
    for lam in (lam5,lamb[0]):
        if not lam: continue
        p=pois_tot(lam,6); p.append(1-sum(p))
        for i in range(8): e.setdefault(i,[]).append(ev(p[i],ttg.get(f"s{i}")))
    print("   总进球 " + " ".join(f"{i}球@{ttg.get('s%d'%i)}:{min(e[i]):+.0f}~{max(e[i]):+.0f}%" for i in range(8)))
    cells=[]
    for i in range(6):
        for j in range(6):
            k=f"s{i:02d}s{j:02d}"
            if k in crs and crs[k] not in (None,"-","0"):
                ps=[m2[(i,j)] for m2 in res["_mat"]]; cells.append((k,float(crs[k]),min(ps),max(ps)))
    top=sorted(cells,key=lambda c:-c[3]*c[1])[:3]
    print("   比分按 EV 上限排序 " + " | ".join(f"{c[0][1:3]}:{c[0][4:6]}@{c[1]:g} EV {c[2]*c[1]*100-100:+.0f}~{c[3]*c[1]*100-100:+.0f}%(p{c[2]*100:.1f}%~{c[3]*100:.1f}%)" for c in top)+f" | 最高口径为正 {sum(1 for c in cells if c[3]*c[1]>1)}/{len(cells)}")
    print("   " + " ; ".join(info) + (" ｜[注] 主源亚指不足 3 家，'主源中位'口径改用 BE 主流盘口" if (not a5 or a5.get("n",0)<3) else "") + (" ｜[注] " + "；".join(notes) if notes else ""))
    def cell(dd, name, c):
        return {"odds": float(dd[c]), "p_min": min(res[name]), "p_max": max(res[name])} if dd.get(c) and name in res else None
    ALL.append({"no": m["matchNumStr"], "home": g["home"], "away": g["away"], "line": gl,
        "had": {n: cell(had, n, c) for n, c in (("主胜", "h"), ("平", "d"), ("客胜", "a"))},
        "hhad": {n: cell(hh, n, c) for n, c in (("让胜", "h"), ("让平", "d"), ("让负", "a"))}})
json.dump(ALL,open(sys.argv[1]+".cells.json","w"),ensure_ascii=False)
