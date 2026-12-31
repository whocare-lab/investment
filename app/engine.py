"""分析層：短期分數（經回測校準）、公司體質、現金流真偽、估值、同業比較與白話結論。"""
import datetime as dt
import json, math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import data
from data import DataError

CAL = json.loads((Path(__file__).resolve().parent / "calibration.json").read_text("utf-8"))
CALENDAR = json.loads((Path(__file__).resolve().parent / "calendar.json").read_text("utf-8"))
CYCLICAL = {"01", "03", "10", "14", "15", "17", "21", "23", "26"}  # 獲利起伏大或看資產的產業，淨值比較可靠
GROUP_NAME = {"revenue": "營收動能", "strength": "股價強度", "stability": "股價穩定度"}
MIN_TURNOVER = 2e7
ok = lambda *v: all(x is not None for x in v)
div = lambda a, b: a / b if ok(a, b) and b else None
pc = lambda x, d=1: "—" if x is None else f"{x*100:.{d}f}%"
sg = lambda x, d=1: "—" if x is None else f"{x*100:+.{d}f}%"


def clean(x):
    if isinstance(x, dict): return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [clean(v) for v in x]
    if hasattr(x, "item"): x = x.item()
    return None if isinstance(x, float) and not math.isfinite(x) else x


# ---------- 短期分數（公式必須與 research/signals.py 一致） ----------
def price_features(px):
    a = np.array([p[2] for p in px]); c = np.array([p[1] for p in px]); v = np.array([p[3] for p in px], float)
    if len(a) < 126: return None
    d = np.diff(a[-15:]); up, dn = d[d > 0].sum(), -d[d < 0].sum()
    return dict(mom5=a[-1] / a[-6] - 1, hi120=a[-1] / a[-120:].max() - 1, rsi=100 * up / (up + dn) if up + dn else 50.0,
                volat=-float(np.std(np.diff(np.log(a[-61:])))), jump=bool((np.abs(np.diff(a[-120:]) / a[-120:-1]) > .25).any()), turnover=float(np.mean(c[-20:] * v[-20:])))


def revenue_features(r):
    if not r or r["yoy"][0] is None: return None
    y = r["yoy"]
    return dict(rev_yoy=y[0], rev_acc=float(np.mean(y[:3]) - np.mean(y[3:]))) if ok(*y) else dict(rev_yoy=y[0])


def pct(k, v): return float(np.interp(v, CAL["grid"][k], np.linspace(0, 100, 21)))


def short_score(px, rev):
    f, r = price_features(px), revenue_features(rev)
    if not f or not r: return None
    x = {**f, **r}; g = {n: float(np.mean([pct(k, x[k]) for k in ks if k in x])) for n, ks in CAL["groups"].items()}
    return dict(score=float(np.mean(list(g.values()))), groups=g, features=x)


def odds(score):
    return next(b for b in CAL["tables"]["all"] if score < b["hi"] or b["hi"] == 100)


# ---------- 財報整理 ----------
def pivot(rows):
    out = {}
    for r in rows:
        if not r["type"].endswith("_per"): out.setdefault(r["date"], {})[r["type"]] = r["value"]
    return dict(sorted(out.items()))


def q_label(d): return f"{d[:4]}Q{(int(d[5:7]) + 2) // 3}"


def pick(row, *ks): return next((row[k] for k in ks if row.get(k) is not None), None)


def single_quarters(cf, *ks):
    """現金流量表是年初累計數，換算成單季。"""
    out = {}
    for d, r in cf.items():
        v = pick(r, *ks); q = (int(d[5:7]) + 2) // 3
        if q > 1:
            prev = next((p for e, p in cf.items() if e[:4] == d[:4] and (int(e[5:7]) + 2) // 3 == q - 1), None)
            b = pick(prev, *ks) if prev else None; v = v - b if ok(v, b) else None
        out[d] = v
    return out


def last4(s):
    k = sorted(s)[-4:]
    if len(k) < 4 or any(s[x] is None for x in k): return None
    a, b = k[0], k[-1]
    return sum(s[x] for x in k) if (int(b[:4]) * 12 + int(b[5:7])) - (int(a[:4]) * 12 + int(a[5:7])) == 9 else None


def statements(code, fin):
    start = f"{dt.date.today().year - 4}-01-01"
    names = ("TaiwanStockFinancialStatements", "TaiwanStockBalanceSheet", "TaiwanStockCashFlowsStatement", "TaiwanStockMonthRevenue")
    with ThreadPoolExecutor(4) as p: inc, bs, cf, mr = p.map(lambda n: data.finmind(n, code, start), names)
    inc, bs, cf = pivot(inc), pivot(bs), pivot(cf)
    if not inc or not bs: raise DataError("這檔股票沒有足夠的財報資料。")
    ni_s = {d: pick(r, "IncomeAfterTaxes", "IncomeAfterTax", "IncomeFromContinuingOperations") for d, r in inc.items()}
    par_s = {d: pick(r, "EquityAttributableToOwnersOfParent", "IncomeAfterTaxes", "IncomeAfterTax") for d, r in inc.items()}
    ocf_s = single_quarters(cf, "CashFlowsFromOperatingActivities", "NetCashInflowFromOperatingActivities")
    cap_s = single_quarters(cf, "PropertyAndPlantAndEquipment"); eps_s = {d: r.get("EPS") for d, r in inc.items()}
    years = list(range(dt.date.today().year - 3, dt.date.today().year + 1))
    quarters = []
    for d, r in inc.items():
        rev = r.get("Revenue"); m = lambda k: div(r.get(k), rev) if not fin and rev and rev > 0 else None
        quarters.append(dict(q=q_label(d), date=d, rev=rev, eps=r.get("EPS"), ni=ni_s[d], ocf=ocf_s.get(d), fcf=ocf_s[d] + cap_s[d] if ok(ocf_s.get(d), cap_s.get(d)) else None,
                             gm=m("GrossProfit"), om=m("OperatingIncome"), nm=div(ni_s[d], rev) if not fin and rev and rev > 0 else None))
    bal = []
    for d, r in bs.items():
        g = r.get
        debt = sum(g(k) or 0 for k in ("ShorttermBorrowings", "BondsPayable", "LongtermBorrowings", "LongtermLiabilitiesCurrentPortion", "ShorttermNotesAndBillsPayable"))
        ar = sum(g(k) or 0 for k in ("AccountsReceivableNet", "AccountsReceivableDuefromRelatedPartiesNet"))
        bal.append(dict(q=q_label(d), date=d, assets=g("TotalAssets"), liab=g("Liabilities"), equity=g("Equity"), parent=pick(r, "EquityAttributableToOwnersOfParent", "Equity"),
                        ca=g("CurrentAssets"), cl=g("CurrentLiabilities"), cash=g("CashAndCashEquivalents"), inv=g("Inventories"), ar=ar or None, ppe=g("PropertyPlantAndEquipment"),
                        debt=debt, retained=g("RetainedEarnings"), capital=pick(r, "CapitalStock", "OrdinaryShare"), short=g("ShorttermBorrowings")))
    def total(end, *ks):
        """截至第 end 季（由新往舊數）的連續四季合計。"""
        ds = sorted(inc)[:len(inc) - end][-4:]; return last4({d: pick(inc[d], *ks) for d in ds})
    struct = []
    for end in (0, 4):
        rev, gp, op, pre, net = (total(end, *k) for k in (("Revenue",), ("GrossProfit",), ("OperatingIncome",), ("PreTaxIncome",), ("IncomeAfterTaxes", "IncomeAfterTax")))
        x = bal[-1 - end] if len(bal) > end else None
        struct.append(dict(rev=rev, cost=(rev - gp) / rev, opex=(gp - op) / rev, op=op / rev, other=(pre - op) / rev, tax=(pre - net) / rev, net=net / rev, op_amt=op, pre_amt=pre,
            turn=div(rev, x["assets"]) if x else None, lev=div(x["assets"], x["equity"]) if x else None) if ok(rev, gp, op, pre, net) and rev > 0 and not fin else None)
    monthly = {r["revenue_year"] * 12 + r["revenue_month"] - 1: r["revenue"] for r in mr}
    b = bal[-1]; old = next((x for x in bal if x["date"][5:] == b["date"][5:] and int(x["date"][:4]) == int(b["date"][:4]) - 1), None)
    ttm = dict(eps=last4(eps_s), ni=last4(ni_s), ocf=last4(ocf_s), parent=last4(par_s), fcf=last4({x["date"]: x["fcf"] for x in quarters}))
    ttm["roe"] = div(ttm["parent"], b["parent"])
    return dict(quarters=quarters, balance=bal, monthly=monthly, ttm=ttm, b=b, old=old, years=years, eps_s=eps_s, par_s=par_s, struct=struct)


def card(name, value, tone, plain, how): return dict(name=name, value=value, tone=tone, plain=plain, how=how)


# ---------- 各主題解讀 ----------
def cash_section(s, fin, ind):
    if fin: return dict(tone="info", title="金融股不適用這項檢查", text="銀行、保險的現金流會被存放款和保單進出大幅影響，拿來判斷「真賺假賺」會誤判，所以不列入評分。", ratio=None)
    n, o, f = s["ttm"]["ni"], s["ttm"]["ocf"], s["ttm"]["fcf"]
    if not ok(n, o): return dict(tone="info", title="現金流資料不足", text="近四季資料不完整，無法判斷。", ratio=None)
    r = o / n if n > 0 else None
    if n <= 0: t = ("bad" if o <= 0 else "warn", "目前是虧損的", f"近四季帳面虧損 {abs(n)/1e8:,.1f} 億元" + ("，本業也沒有收進現金。" if o <= 0 else f"，但本業仍收進 {o/1e8:,.1f} 億元現金，還有周轉能力。"))
    elif o <= 0: t = ("bad", "帳面賺錢，但現金沒進來", f"帳上賺 {n/1e8:,.1f} 億元，本業現金反而流出 {-o/1e8:,.1f} 億元。常見原因是貨賣了錢還沒收到，或囤了太多存貨。")
    elif r >= 1: t = ("good", "是真賺錢", f"帳上每賺 100 元，實際收進約 {r*100:,.0f} 元現金。")
    elif r >= .6: t = ("ok", "大致是真賺錢", f"帳上每賺 100 元，實際收進約 {r*100:.0f} 元現金，差額多半還卡在應收帳款或存貨。")
    else: t = ("warn", "帳面比實際好看", f"帳上每賺 100 元，只收進約 {r*100:.0f} 元現金，要留意客戶欠款和存貨。")
    extra = "" if f is None else (f" 扣掉買設備、蓋廠房後，還剩 {f/1e8:,.1f} 億元可以自由運用。" if f > 0 else f" 但扣掉買設備、蓋廠房後還差 {-f/1e8:,.1f} 億元，要靠存款或借錢補。")
    if ind == "14": extra += " 營建業是蓋好交屋才認列收入，現金流忽正忽負很常見，要多看幾年。"
    return dict(tone=t[0], title=t[1], text=t[2] + extra, ratio=r, ni=n, ocf=o, fcf=f)


def cash_compare(s, row, peers, fin):
    """現金流和同業比（年初至今累計）、和自己過去三年比。"""
    if fin or not row.get("season"): return None
    cf = data.cashflows(row["year"], row["season"]); vals = {}
    for x in peers:
        if x.get("rev") and x["rev"] > 0 and x["code"] in cf and x.get("season") == row["season"]: vals[x["code"]] = cf[x["code"]] / x["rev"]
    me = vals.get(row["code"]); p = pos_in(list(vals.values()), me); yrs = []
    for y in s["years"]:
        q = [x for x in s["quarters"] if x["q"].startswith(str(y))]
        if not q or any(x["ni"] is None or x["ocf"] is None for x in q) or (y < s["years"][-1] and len(q) < 4): continue
        n, o = sum(x["ni"] for x in q), sum(x["ocf"] for x in q); f = [x["fcf"] for x in q]
        yrs.append(dict(year=y, quarters=len(q), ni=n, ocf=o, fcf=sum(f) if ok(*f) else None, ratio=o / n if n > 0 else None))
    full = [x for x in yrs if x["quarters"] == 4]; n3, o3 = sum(x["ni"] for x in full), sum(x["ocf"] for x in full)
    if not full: own = None
    elif n3 <= 0: own = f"過去 {len(full)} 個完整年度合計是虧損的，本業現金合計 {o3/1e8:,.0f} 億元。"
    else: own = f"過去 {len(full)} 個完整年度合計，帳上每賺 100 元收進約 {o3/n3*100:,.0f} 元現金，" + ("長期看是真賺錢。" if o3 / n3 >= 1 else "長期看大致有收到錢。" if o3 / n3 >= .6 else "長期看現金明顯跟不上帳面獲利。")
    return dict(value=me, pos=p, median=float(np.median(list(vals.values()))) if len(vals) >= 5 else None, count=len(vals), years=yrs, own=own, tone=None if p is None else "good" if p >= .67 else "ok" if p >= .33 else "warn",
        plain="同業資料不足，無法比較。" if p is None else (f"每賣 100 元，本業收進約 {me*100:.0f} 元現金，" if me >= 0 else f"每賣 100 元，本業反而流出約 {-me*100:.0f} 元現金，") + ("在同業中墊底。" if p < .01 else f"在同業裡排前 {max(round((1-p)*100),1)}%。" if p >= .5 else f"只贏過 {p*100:.0f}% 的同業。"))


def structure_section(s):
    """獲利結構：每 100 元營收的去向，以及 ROE 靠什麼撐起來（杜邦分析）。"""
    a, b = s["struct"]
    if not a: return None
    share = a["other"] / (a["op"] + a["other"]) if a["op"] + a["other"] > 0 else None
    if a["op"] <= 0: t = ("bad", "本業沒有賺錢", "賣東西的錢還不夠付成本和費用" + ("，目前靠業外收入撐住獲利，這種錢不一定每年都有。" if a["net"] > 0 else "。"))
    elif share is not None and share > .4: t = ("warn", "獲利有不少來自業外", f"稅前獲利約有 {share*100:.0f}% 不是本業賺的，例如投資收益、匯兌或處分資產，不一定能重複。")
    elif b and a["op"] < b["op"] - .02: t = ("warn", "靠本業賺錢，但利潤變薄", f"近四季本業利潤率從一年前的 {pc(b['op'])} 降到 {pc(a['op'])}。")
    else: t = ("good", "獲利主要靠本業，結構健康", f"近四季每賣 100 元，本業留下 {a['op']*100:.1f} 元" + (f"，一年前是 {b['op']*100:.1f} 元。" if b else "。"))
    kind = None
    if ok(a["turn"], a["lev"]):
        if a["net"] <= 0: kind = "目前虧損，股東報酬率是負的。"
        elif a["lev"] > 2.5: kind = f"這家公司的報酬率有一部分是靠借錢放大的（資產是股東資金的 {a['lev']:.1f} 倍），景氣不好時會反過來傷害股東。"
        elif a["net"] >= .15: kind = "屬於「高利潤型」：靠產品利潤高賺錢，通常代表有技術或品牌優勢。"
        elif a["turn"] >= 1: kind = "屬於「薄利多銷型」：單筆賺得少，靠資產周轉快賺錢，最怕生意量下滑。"
        else: kind = "利潤率和周轉速度都不突出，要靠其中一項進步，報酬率才會提升。"
    return dict(tone=t[0], title=t[1], text=t[2], now=a, prev=b, kind=kind)


def next_dates(t=None):
    t = t or dt.date.today()
    def third_wed(y, m): d = dt.date(y, m, 1); return d + dt.timedelta(days=(2 - d.weekday()) % 7 + 14)
    nx = lambda y, m: (y + 1, 1) if m == 12 else (y, m + 1)
    w = third_wed(t.year, t.month); w = w if w >= t else third_wed(*nx(t.year, t.month)); rev = dt.date(t.year, t.month, 10); rev = rev if rev >= t else dt.date(*nx(t.year, t.month), 10)
    return [dict(name="台指期與選擇權結算日", date=w.isoformat()), dict(name="上月營收公布期限", date=rev.isoformat()), dict(name="本月最後一天", date=(dt.date(*nx(t.year, t.month), 1) - dt.timedelta(days=1)).isoformat())]


def calendar(): return dict(CALENDAR, dates=next_dates(), today=dt.date.today().isoformat())


def balance_section(s, fin):
    b, o = s["b"], s["old"]; micro = []; debt = div(b["liab"], b["assets"])
    if not fin:
        cr = div(b["ca"], b["cl"]); micro.append(card("短期還債能力（流動比率）", "—" if cr is None else f"{cr:.2f} 倍", None if cr is None else "good" if cr >= 1.5 else "ok" if cr >= 1 else "bad",
            "一年內要還的錢，手上資源夠還。" if cr and cr >= 1 else "一年內要還的錢比手上可動用的資源多，資金較緊。", "一年內能變現的資產 ÷ 一年內要還的債。大於 1.5 算寬裕，低於 1 要小心。"))
        net = b["cash"] - b["debt"] if b["cash"] is not None else None
        micro.append(card("現金扣掉借款", "—" if net is None else f"{net/1e8:,.0f} 億元", None if net is None else "good" if net >= 0 else "ok" if b["parent"] and -net < b["parent"] * .5 else "warn",
            "現金比借款多，不怕銀行抽銀根。" if net is not None and net >= 0 else "借款比現金多，利率上升時負擔會加重。", "手上現金 − 銀行借款與公司債。"))
        if o:
            q = {x["date"]: x["rev"] for x in s["quarters"]}; rg = div(q.get(b["date"]), q.get(o["date"])); rg = rg - 1 if rg else None
            for k, nm, why in (("inv", "存貨", "東西可能賣不掉"), ("ar", "應收帳款（客戶欠款）", "客戶可能拖著沒付錢")):
                g = div(b[k], o[k])
                if g is None or rg is None: continue
                g -= 1; gap = g - rg
                micro.append(card(f"{nm}增加速度", f"{sg(g,0)}（營收 {sg(rg,0)}）", "good" if gap <= .05 else "ok" if gap <= .2 else "warn",
                    "沒有比營收成長快，正常。" if gap <= .05 else f"比營收成長快，{why}，值得追蹤。" if gap > .2 else "略快於營收，還在可接受範圍。", "和去年同一季比。增加得比營收快很多，是警訊。"))
    macro = [card("負債比率", pc(debt, 0), None if debt is None else "info" if fin else "good" if debt < .5 else "ok" if debt < .65 else "warn",
        "金融業用存戶的錢營運，負債高是常態。" if fin else "" if debt is None else f"公司每 100 元資產裡，有 {debt*100:.0f} 元是欠別人的。", "總負債 ÷ 總資產。一般產業低於 50% 較穩。")]
    if o and o["parent"] and o["parent"] > 0:
        g = b["parent"] / o["parent"] - 1; macro.append(card("公司身價（淨值）一年變化", sg(g), "good" if g > .05 else "ok" if g >= 0 else "warn",
            "股東擁有的家底變厚了。" if g > 0 else "股東擁有的家底變薄了，可能是虧損或配息多於獲利。", "資產 − 負債 = 淨值，等於公司真正屬於股東的部分。"))
    re = div(b["retained"], b["parent"])
    if re is not None and b["parent"] > 0: macro.append(card("淨值有多少是自己賺來的", pc(re, 0), "good" if re > .4 else "ok" if re > .1 else "warn",
        "家底主要是歷年獲利累積。" if re > .4 else "家底多半是股東出的錢，不是賺來的。" if re >= 0 else "歷年累計仍是虧損。", "保留盈餘 ÷ 淨值。越高代表公司越會自己賺錢長大。"))
    return dict(micro=micro, macro=macro, debt=debt, cr=None if fin else div(b["ca"], b["cl"]))


def pos_in(vals, v):
    vals = [x for x in vals if x is not None]
    return None if v is None or len(vals) < 5 else float(np.mean([x < v for x in vals]))


def compete_section(row, peers, s):
    out = []
    for k, nm, how in (("gm", "毛利率", "賣 100 元東西，扣掉材料與製造成本後剩多少。越高代表產品越有特色、越不用削價。"), ("om", "營業利益率", "再扣掉薪水、行銷、研發後剩多少，看本業會不會經營。"),
                       ("nm", "淨利率", "全部費用和稅都扣完，真正放進口袋的比例。"), ("roe", "股東權益報酬率 ROE（年化）", "股東每投入 100 元，公司一年幫忙賺多少。"), ("rev_yoy", "最新月營收年增率", "和去年同月比，生意變好或變差。")):
        v = row.get(k); p = pos_in([x.get(k) for x in peers], v)
        if p is None: continue
        r = round((1 - p) * 100); out.append(dict(key=k, name=nm, value=v, pos=p, tone="good" if p >= .67 else "ok" if p >= .33 else "warn", median=float(np.median([x[k] for x in peers if x.get(k) is not None])),
            plain=f"在同業裡排前 {max(r,1)}%" if p >= .5 else f"贏過 {p*100:.0f}% 的同業", how=how))
    core = [x["pos"] for x in out if x["key"] in ("gm", "om", "nm", "roe")]
    a = float(np.mean(core)) if core else None
    title = "資料不足" if a is None else "同業中的前段班" if a >= .67 else "同業中的中段班" if a >= .33 else "同業中的後段班"
    q = s["quarters"]; trend = None
    if len(q) >= 5 and ok(q[-1]["gm"], q[-5]["gm"]):
        d = q[-1]["gm"] - q[-5]["gm"]; trend = f"最新一季毛利率 {pc(q[-1]['gm'])}，比去年同季{'增加' if d >= 0 else '減少'} {abs(d)*100:.1f} 個百分點，" + ("競爭力正在變強。" if d > .01 else "競爭力正在變弱。" if d < -.01 else "大致持平。")
    size = sorted([x["rev"] for x in peers if x.get("rev")], reverse=True)
    return dict(title=title, avg=a, items=out, trend=trend, size=f"營收規模在 {len(size)} 家可比同業中排第 {size.index(row['rev']) + 1}。" if row.get("rev") in size else "")


def season_section(s):
    m = s["monthly"]; last = max(m) if m else None; res = dict(quarters=None, same=[], text="")
    full = [y for y in s["years"] if all((y * 12 + k) in m for k in range(12))]
    if full:
        sh = [float(np.mean([sum(m[y*12+q*3+k] for k in range(3)) / sum(m[y*12+k] for k in range(12)) for y in full])) for q in range(4)]
        per = [[sum(m[y*12+q*3+k] for k in range(3)) / sum(m[y*12+k] for k in range(12)) for q in range(4)] for y in full]
        hi, lo = int(np.argmax(sh)), int(np.argmin(sh)); same_hi = sum(int(np.argmax(p)) == hi for p in per); gap = sh[hi] - sh[lo]
        res.update(quarters=sh, years=full, per=per, amounts={y: [sum(m[y*12+q*3+k] for k in range(3)) if all(y*12+q*3+k in m for k in range(3)) else None for q in range(4)] for y in s["years"]}, text="四季營收很平均，沒有明顯淡旺季。" if gap < .03 else f"每年最旺的季節不固定，看不出穩定的淡旺季（參考過去 {len(full)} 個完整年度）。" if same_hi * 2 <= len(full) and len(full) > 1
            else f"旺季是第 {hi+1} 季、淡季是第 {lo+1} 季（{len(full)} 個完整年度中，有 {same_hi} 年是第 {hi+1} 季最高）。")
    if last is not None: res["same"] = [dict(label=f"{k//12}年{k%12+1}月", rev=m.get(k)) for k in (last - 24, last - 12, last)]
    return res


def month_returns(px):
    ends = {}
    for d, c, a, v in px: ends[d[:7]] = a
    keys = sorted(ends); ret = {k: ends[k] / ends[p] - 1 for p, k in zip(keys, keys[1:])}; t = dt.date.today()
    def row(y, m, n): return dict(month=m, items=[dict(year=y - k, ret=ret.get(f"{y-k}-{m:02d}")) for k in range(n, -1, -1) if f"{y-k}-{m:02d}" in ret])
    nm, ny = (1, t.year + 1) if t.month == 12 else (t.month + 1, t.year)
    return [row(t.year, t.month, 2), row(ny, nm, 3)]


def returns(px):
    a = [p[2] for p in px]; back = lambda n: a[-1] / a[-1 - n] - 1 if len(a) > n else None
    def since(days):
        t = (dt.date.fromisoformat(px[-1][0]) - dt.timedelta(days=days)).isoformat()
        return a[-1] / next(p[2] for p in reversed(px) if p[0] <= t) - 1 if px[0][0] <= t else None
    return dict(d5=back(5), m1=since(30), m3=since(91), y1=since(365), y3=since(1096))


def valuation(code, row, peers):
    try: h = data.finmind("TaiwanStockPER", code, f"{dt.date.today().year - 3}-01-01")
    except DataError: h = []
    out = {}; focus = "pb" if row["ind"] in CYCLICAL or not row.get("pe") or row["pe"] > 100 else "pe"
    for k, f, nm in (("pe", "PER", "本益比"), ("pb", "PBR", "股價淨值比")):
        v = [x[f] for x in h if x[f] and x[f] > 0]; cur = row.get(k)
        p = float(np.mean([x < cur for x in v])) if len(v) > 100 and cur else None
        pv = [x[k] for x in peers if x.get(k) and x[k] > 0]; pm = float(np.median(pv)) if len(pv) >= 5 else None
        band = [float(x) for x in np.percentile(v, [25, 50, 75])] if len(v) >= 250 else None
        out[k] = dict(band=band, count=len(v), name=nm, focus=k == focus, peer_median=pm, peer_text=None if not (cur and pm) else "公司目前幾乎沒賺錢，本益比會失真，請改看股價淨值比。" if k == "pe" and cur > 100 else f"比同業中間值{'貴' if cur > pm else '便宜'} {abs(cur/pm-1)*100:.0f}%。" if abs(cur / pm - 1) > .05 else "和同業中間值差不多。", value=cur, pos=p, median=float(np.median(v)) if v else None, tone=None if p is None else "good" if p < .33 else "ok" if p < .75 else "warn",
            plain="目前沒有可用數值（多半是虧損）。" if not cur else "歷史資料不足，無法比較。" if p is None else f"比過去約三年 {p*100:.0f}% 的日子都貴。" if p >= .5 else f"比過去約三年 {(1-p)*100:.0f}% 的日子都便宜。")
    return out


def investment(s, row, val, price, fin):
    """Historical multiples and capital efficiency are separate from the short-term score."""
    t, b, old = s["ttm"], s["b"], s["old"]
    key = "pb" if fin or val["pb"]["focus"] or (t["eps"] or 0) <= 0 else "pe"
    unit = row.get("bvps") if key == "pb" else t["eps"]
    band = val[key]["band"]
    values = [unit * x for x in band] if band and (unit or 0) > 0 else None
    margin = 1 - price / values[1] if values and price > 0 else None
    r = dict(key=key, unit=unit, values=values, margin=margin, roe=t["roe"],
             roic=None, tax=None, debt_weight=None, fcf=None, capex=None)
    if fin:
        return r
    r["fcf"] = t["fcf"]
    if ok(t["ocf"], t["fcf"]):
        r["capex"] = t["ocf"] - t["fcf"]
    op = s["struct"][0]
    if not op or op["pre_amt"] <= 0 or b["date"] != s["quarters"][-1]["date"]:
        return r
    tax = (op["pre_amt"] - t["ni"]) / op["pre_amt"] if t["ni"] is not None else None
    if tax is None or not 0 <= tax <= 1:
        return r
    r["tax"] = tax
    if (row.get("mcap") or 0) > 0:
        r["debt_weight"] = b["debt"] / (b["debt"] + row["mcap"])
    if old and all(ok(x["equity"], x["cash"]) for x in (old, b)):
        capital = [x["equity"] + x["debt"] - x["cash"] for x in (old, b)]
        if min(capital) > 0:
            r["roic"] = op["op_amt"] * (1 - tax) / np.mean(capital)
    return r


def peg_section(row, par):
    """本益成長比 = 本益比 ÷ 獲利成長率（%）。成長率看歸屬母公司淨利，不看 EPS，股票分割或配股才不會變成假衰退。
    近一年和近三年平均取較慢的，避免單一年暴衝讓數字假便宜。par：{季底日: 單季淨利}。"""
    ds = sorted(par); t = lambda back: last4({d: par[d] for d in (ds[:-back] if back else ds)[-4:]}); now, y1, y3 = t(0), t(4), t(12)
    pe = row.get("pe"); g1 = now / y1 - 1 if ok(now, y1) and y1 > 0 else None; g3 = (now / y3) ** (1 / 3) - 1 if ok(now, y3) and y3 > 0 and now > 0 else None
    r = dict(value=None, pe=pe, g1=g1, g3=g3, growth=None, tone="info", label="不適用", trust=False)
    if not pe or pe <= 0 or not now or now <= 0: return dict(r, plain="公司近四季沒有賺錢，算不出 PEG。請改看現金和負債。")
    if g1 is None: return dict(r, plain="一年前虧損或財報不足，算不出成長率，PEG 不適用。")
    g = min(x for x in (g1, g3) if x is not None); r["growth"] = g; which = "近三年平均每年" if g3 is not None and g3 < g1 else "近一年"
    if g <= 0: return dict(r, tone="warn", label="沒有成長", plain=f"{which}獲利{'減少 ' + pc(-g) if round(-g * 100) else '幾乎沒有增加'}，PEG 不適用。本益比再低，也可能是因為獲利正在變差。")
    v = pe / (g * 100); base = f"本益比 {pe:.1f} 倍 ÷ {which}獲利成長 {g*100:.1f}%。"; r["value"] = v
    if row["ind"] in CYCLICAL: return dict(r, label="僅供參考", plain=base + "這個產業的獲利起伏大或特別看重資產，PEG 容易失真，請優先看股價淨值比。")
    if g > .5: return dict(r, label="成長太快", plain=base + "成長超過 50% 很難一直維持，PEG 會低得不真實，不能當成便宜。")
    if g < .03: return dict(r, tone="warn", label="成長很慢", plain=base + "成長太慢時 PEG 會變得非常大，看本益比和殖利率比較有用。")
    tone, label, say = ("good", "偏便宜", "以過去的成長速度來看，股價不算貴。") if v < 1 else ("ok", "大致合理", "價格和成長速度大致相當。") if v <= 2 else ("warn", "偏貴", "股價已經反映較高的成長期待，成長一放慢就容易修正。")
    return dict(r, tone=tone, label=label, trust=True, plain=base + say)


def volume_section(px):
    """最近一個交易日的成交量，和「之前」7 日、10 日平均比（平均不含當天）。單位是張。"""
    v = [(p[0], (p[3] or 0) / 1000) for p in px]
    if len(v) < 11 or not v[-1][1]: return None
    avg = lambda n: sum(x[1] for x in v[-n-1:-1]) / n
    a7, a10 = avg(7), avg(10)
    if not a7 or not a10: return None
    return dict(date=v[-1][0], last=v[-1][1], avg7=a7, avg10=a10, r7=v[-1][1] / a7, r10=v[-1][1] / a10, change=px[-1][1] / px[-2][1] - 1, days=[x[0] for x in v[-11:]], bars=[x[1] for x in v[-11:]])


INST = {"Foreign_Investor": "foreign", "Foreign_Dealer_Self": "foreign", "Investment_Trust": "trust", "Dealer_self": "dealer", "Dealer_Hedging": "dealer"}


def _inst_surge(series):
    """以前 10 個交易日（不含最新一日）之每日買賣超絕對值平均為基準，計算最新一日倍數與異常方向。"""
    if len(series) < 11: return None, None, None
    avg10 = sum(abs(x) for x in series[-11:-1]) / 10
    if avg10 <= 0: return 0.0, None, None
    last = series[-1]; ratio = abs(last) / avg10
    surge = "buy" if last > avg10 else "sell" if last < -avg10 else None
    return avg10, ratio, surge


def institutions(code):
    """三大法人買賣超（張）：最近一日、近 5 日、近 10 日、近 20 日，合計連續天數，以及前 10 日均量倍數。"""
    try: h = data.finmind("TaiwanStockInstitutionalInvestorsBuySell", code, (dt.date.today() - dt.timedelta(days=45)).isoformat(), 4 * data.HOUR)
    except DataError: return None
    d = {}
    for r in h:
        k = INST.get(r["name"])
        if k: d.setdefault(r["date"], dict(foreign=0, trust=0, dealer=0))[k] += (r["buy"] - r["sell"]) / 1000
    days = sorted(d)[-20:]
    if not days: return None
    tot = [sum(d[x].values()) for x in days]; sign = lambda x: (x > 0) - (x < 0); run = 0
    for t in reversed(tot):
        if not sign(tot[-1]) or sign(t) != sign(tot[-1]): break
        run += 1
    cols = [n for n in (1, 5, 10, 20) if n == 1 or len(days) >= n]
    rows = []
    for k, nm in (("foreign", "外資"), ("trust", "投信"), ("dealer", "自營商")):
        ser = [d[x][k] for x in days]; a10, rat, srg = _inst_surge(ser)
        rows.append(dict(key=k, name=nm, values=[sum(ser[-n:]) for n in cols], avg10=a10, ratio=rat, surge=srg))
    ta10, trat, tsrg = _inst_surge(tot)
    return dict(date=days[-1], cols=cols, rows=rows, total=[sum(tot[-n:]) for n in cols], run=run * sign(tot[-1]),
                total_avg10=ta10, total_ratio=trat, total_surge=tsrg)


def event_study(px):
    """歷史事件前後表現回測（使用現有約 4 年還原股價，零額外 API 請求）：
    1. 除權息日（由 adjclose / close 比值階梯跳升自動偵測）
    2. 財報法定公布窗期（3/31、5/15、8/14、11/14 附近交易日）
    3. 每月營收公布窗期（每月 10 日附近交易日）
    統計 T-5~T、T~T+5、T~T+20 之還原平均報酬率與上漲勝率。"""
    if not px or len(px) < 60: return None
    ds = [p[0] for p in px]; cls = [p[1] for p in px]; adj = [p[2] for p in px]
    d0, d1 = dt.date.fromisoformat(ds[0]), dt.date.fromisoformat(ds[-1])

    def nearest_after(target):
        if target < d0 or target > d1: return None
        iso = target.isoformat()
        for i, d in enumerate(ds):
            if d >= iso:
                return i if (dt.date.fromisoformat(d) - target).days <= 7 else None
        return None

    # 1. 自動偵測除權息日：除權息當日 close 下調而 adjclose 平滑，故 adj/close 比值顯著跳升
    ex_idx = []
    for i in range(1, len(px)):
        if cls[i - 1] > 0 and cls[i] > 0 and adj[i - 1] > 0 and adj[i] > 0:
            jump = (adj[i] / cls[i]) / (adj[i - 1] / cls[i - 1]) - 1
            if 0.001 <= jump <= 0.35 and (not ex_idx or i - ex_idx[-1] >= 10):
                ex_idx.append(i)

    # 2. 財報法定公布窗期（3/31 年報、5/15 Q1、8/14 Q2、11/14 Q3）
    rep_idx = sorted({idx for y in range(d0.year, d1.year + 1) for m, day in ((3, 31), (5, 15), (8, 14), (11, 14))
                      if (idx := nearest_after(dt.date(y, m, day))) is not None})

    # 3. 每月營收公布窗期（每月 10 日）
    rev_idx = sorted({idx for y in range(d0.year, d1.year + 1) for m in range(1, 13)
                      if (idx := nearest_after(dt.date(y, m, 10))) is not None})

    def stat(idxs, step):
        vals = []
        for i in idxs:
            if step < 0 and i + step >= 0 and adj[i + step] > 0:
                vals.append(adj[i] / adj[i + step] - 1)
            elif step > 0 and i + step < len(adj) and adj[i] > 0:
                vals.append(adj[i + step] / adj[i] - 1)
        n = len(vals)
        if n < 3: return dict(n=n, mean=None, win=None)
        return dict(n=n, mean=float(np.mean(vals)), win=float(np.mean([v > 0 for v in vals])))

    rows = []
    for key, name, note, idxs in (
        ("exdiv", "除權息日", "由還原股價比值自動偵測（含息報酬）", ex_idx),
        ("report", "財報法定公布窗期", "3/31、5/15、8/14、11/14 附近交易日", rep_idx),
        ("revenue", "每月營收公布窗期", "每月 10 日附近交易日", rev_idx),
    ):
        rows.append(dict(key=key, name=name, note=note, count=len(idxs), dates=[ds[i] for i in idxs[-8:]],
                         pre5=stat(idxs, -5), post5=stat(idxs, 5), post20=stat(idxs, 20)))

    # 客觀中性觀察摘要（不構成投資建議）
    cands = [(r["name"], wnm, r[wk]["mean"], r[wk]["win"], r[wk]["n"])
             for r in rows for wk, wnm in (("pre5", "事件前 5 日"), ("post5", "事件後 5 日"), ("post20", "事件後 20 日"))
             if r[wk]["mean"] is not None]
    if cands:
        hi = max(cands, key=lambda x: x[2]); lo = min(cands, key=lambda x: x[2])
        if abs(hi[2]) < 0.005 and abs(lo[2]) < 0.005:
            summary = f"近 4 年（{ds[0][:4]}–{ds[-1][:4]}）各類事件前後平均波動皆接近 0%，沒有明顯固定方向。"
        else:
            summary = f"近 4 年（{ds[0][:4]}–{ds[-1][:4]}）樣本中，「{hi[0]}」的{hi[1]}平均表現最高（{sg(hi[2])}，勝率 {pc(hi[3], 0)}，{hi[4]} 次）；「{lo[0]}」的{lo[1]}相對最弱（{sg(lo[2])}，勝率 {pc(lo[3], 0)}，{lo[4]} 次）。"
    else:
        summary = "近 4 年有效事件樣本數不足，無法進行統計觀察。"
    return dict(first=ds[0], last=ds[-1], rows=rows, summary=summary)


# ---------- 結論 ----------
def risk_flags(row, turnover, px_date, s=None, cash=None, bal=None, fin=False):
    f = []; r = data.restricted(); today = dt.date.today()
    if r and r.get(row["code"], "") >= today.isoformat(): f.append("目前是「處置股票」，交易受到限制，短線不容易進出。")
    if (today - dt.date.fromisoformat(px_date)).days > 12: f.append(f"最近一次成交是 {px_date}，可能暫停交易。")
    if turnover < MIN_TURNOVER: f.append(f"每天平均成交只有約 {turnover/1e4:,.0f} 萬元，想賣時可能賣不掉。")
    eps = s["ttm"]["eps"] if s else row.get("eps")
    if eps is not None and eps < 0: f.append("公司目前是虧損的。")
    if cash and cash["tone"] == "bad" and (cash.get("ni") or 0) > 0: f.append("帳面賺錢，但近四季本業現金是流出的。")
    if bal and bal["cr"] is not None and bal["cr"] < 1 and (s["b"]["cash"] or 0) < (s["b"]["short"] or 0): f.append("短期資金吃緊：現金不夠還短期借款。")
    return f


JUMP = "近半年股價有不正常的單日跳動，多半是減資或分割造成，短期分數可能失真。"


def worth(items):
    """從幾檔股票中選出短期較值得考慮的。items 需有 code、name、score、verdict。"""
    r = sorted([x for x in items if x.get("verdict")], key=lambda x: (-x["verdict"]["level"], -x["score"]))
    if len(r) < 2: return None
    a = r[0]; lv = a["verdict"]["level"]; tie = [x for x in r if x["verdict"]["level"] == lv and a["score"] - x["score"] < 5]
    who = "、".join(x["name"] for x in tie); codes = [x["code"] for x in tie]
    text = [f"都不建議買，{a['name']}只是分數最高", f"都還不到買點，相對較好：{who}", f"較值得考慮：{who}"][lv] + ("（條件差不多）" if len(tie) > 1 and lv else "")
    return dict(light=a["verdict"]["light"], text=text, codes=codes if lv else [], score=a["score"])


def quick(x, rev):
    """只用股價、營收和基本安全條件的快速評分。"""
    try: px = data.prices(x["code"], x["market"]); sc = short_score(px, rev.get(x["code"]))
    except DataError: return None
    if not sc: return None
    fl = risk_flags(x, sc["features"]["turnover"], px[-1][0]) + ([JUMP] if sc["features"]["jump"] else [])
    return dict(code=x["code"], name=x["name"], score=sc["score"], verdict=verdict(sc["score"], fl), flags=fl, rev_yoy=x["rev_yoy"], hi120=sc["features"]["hi120"], m1=returns(px)["m1"], win=odds(sc["score"])["win"])


def verdict(score, flags):
    lv = 2 if score >= 55 else 1 if score >= 45 else 0
    if len(flags): lv -= 1 if len(flags) == 1 else 2
    lv = max(lv, 0)
    return dict(level=lv, light=("red", "yellow", "green")[lv], title=("現在不適合短期買進", "沒有明顯優勢，先觀望", "短期條件偏好，可以列入考慮")[lv])


def reasons(sc, s, cash, comp, val, rets):
    f, g = sc["features"], sc["groups"]; pro, con = [], []; add = lambda c, a, b: (pro if c else con).append(a if c else b)
    y = f["rev_yoy"]; add(g["revenue"] >= 50, f"生意在成長：最新月營收比去年同月 {sg(y)}。" if y > 0 else f"營收衰退正在縮小（最新月 {sg(y)}）。",
        f"生意在縮小：最新月營收比去年同月 {sg(y)}。" if y < 0 else f"營收雖然比去年同月 {sg(y)}，但成長力道不如多數公司或正在放慢。")
    h = f["hi120"]; add(g["strength"] >= 50, f"股價強勢：距離近半年最高點只差 {pc(-h)}。", f"股價偏弱：比近半年最高點低 {pc(-h)}。" if h < -.1 else "最近幾天的買氣偏弱。")
    add(g["stability"] >= 50, "股價波動比多數股票小，比較不會大起大落。", "股價波動比多數股票大，一個月內大賺大賠都有可能。")
    if cash["tone"] in ("good", "ok"): pro.append(f"{cash['title']}：{cash['text'].split('。')[0]}。")
    elif cash["tone"] in ("bad", "warn"): con.append(f"{cash['title']}：{cash['text'].split('。')[0]}。")
    if comp["avg"] is not None and comp["avg"] >= .67: pro.append("獲利能力是同業中的前段班。")
    if comp["avg"] is not None and comp["avg"] < .33: con.append("獲利能力是同業中的後段班。")
    p = val["pe"]
    if p["pos"] is not None and p["pos"] >= .8: con.append(f"價格偏貴：本益比 {p['value']:.1f} 倍，{p['plain']}")
    if p["pos"] is not None and p["pos"] <= .2: pro.append(f"價格相對便宜：本益比 {p['value']:.1f} 倍，{p['plain']}")
    return pro, con


def peer_group(row, m, rev):
    ps = [dict(x) for x in m.values() if x["ind"] == row["ind"]]
    for x in ps: r = rev.get(x["code"]); x["rev_yoy"] = r["yoy"][0] if r else None
    return ps


def alternatives(row, peers, rev, my):
    """同產業裡先用營收與基本安全條件篩出候選，再用同一套短期分數評比。"""
    def rs(x):
        f = revenue_features(rev.get(x["code"])); return np.mean([pct(k, v) for k, v in f.items()]) if f else -1
    c = [x for x in peers if x["code"] != row["code"] and (x.get("turnover") or 0) > 3e7 and (x.get("eps") or -1) > 0]
    c = sorted(c, key=rs, reverse=True)[:12]; bad = data.restricted() or {}
    def one(x): return quick(x, rev) if x["code"] not in bad else None
    with ThreadPoolExecutor(6) as p: r = [x for x in p.map(one, c) if x and not x["flags"]]
    r = sorted(r, key=lambda x: -x["score"])[:3]; best = r[0] if r and r[0]["score"] >= 55 and r[0]["score"] > my + 5 else None
    return dict(list=r, best=best, checked=len(c))


def resolve(q):
    m = data.market(); n = lambda t: (t or "").replace("臺", "台").replace(" ", "").upper(); q = n(q)
    if not q: raise DataError("請輸入股票名稱或代號。")
    if q in m: return m[q], []
    ex = [x for x in m.values() if n(x["name"]) == q]
    if ex: return ex[0], []
    hit = sorted([x for x in m.values() if q in n(x["name"]) or q in n(x["full"]) or x["code"].startswith(q)], key=lambda x: (not n(x["name"]).startswith(q), -(x.get("mcap") or 0)))
    if len(hit) == 1: return hit[0], []
    return None, [dict(code=x["code"], name=x["name"], market=x["market"], industry=x["industry"]) for x in hit[:8]]


def analyze(code, with_alt=True):
    m = data.market(); row = dict(m[code]); fin = row["ind"] == "17"
    with ThreadPoolExecutor(5) as p:
        fp, fr, fs = p.submit(data.prices, code, row["market"]), p.submit(data.revenue_yoy), p.submit(statements, code, fin)
        fv = p.submit(valuation, code, row, [x for x in m.values() if x["ind"] == row["ind"]]); px, rev, s, val = fp.result(), fr.result(), fs.result(), fv.result()
    if code not in rev and s["monthly"]:
        mo = s["monthly"]; l = max(mo); rev[code] = dict(month=l, yoy=[(mo[k] / mo[k-12] - 1) if mo.get(k) and mo.get(k-12) else None for k in range(l, l-6, -1)])
    peers = peer_group(row, m, rev); row["rev_yoy"] = rev[code]["yoy"][0] if code in rev else None
    sc = short_score(px, rev.get(code))
    if not sc: raise DataError(f"{row['name']} 上市時間太短或缺少營收資料，無法計算短期分數。")
    cash, bal, comp = cash_section(s, fin, row["ind"]), balance_section(s, fin), compete_section(row, peers, s)
    ccmp, struct = cash_compare(s, row, peers, fin), structure_section(s)
    flags = risk_flags(row, sc["features"]["turnover"], px[-1][0], s, cash, bal, fin) + ([JUMP] if sc["features"]["jump"] else []); v = verdict(sc["score"], flags); rets = returns(px)
    pro, con = reasons(sc, s, cash, comp, val, rets); price = px[-1][1]; sd = -sc["features"]["volat"] * 21 ** .5
    a = np.array([p[2] for p in px]); ma = lambda n: [None if i < n - 1 else float(a[i-n+1:i+1].mean()) for i in range(len(a) - 250 if len(a) > 250 else 0, len(a))]
    keep = ("code", "name", "market", "industry", "price", "pe", "pb", "dy", "mcap", "gm", "om", "nm", "roe", "debt", "eps", "bvps", "rev_yoy", "score", "verdict")
    top = sorted([x for x in peers if x.get("mcap")], key=lambda x: -x["mcap"]); rank = next((i + 1 for i, x in enumerate(top) if x["code"] == code), None)
    me = dict(code=code, name=row["name"], score=sc["score"], verdict=v, rev_yoy=row["rev_yoy"], hi120=sc["features"]["hi120"], m1=rets["m1"]); alt = ptop = None; tops = [dict(x) for x in top[:3]]
    if with_alt:
        with ThreadPoolExecutor(3) as p: qs = list(p.map(lambda x: me if x["code"] == code else quick(x, rev), tops))
        for x, q in zip(tops, qs): x.update(score=q and q["score"], verdict=q and q["verdict"])
        ptop = worth([q for q in qs if q] + ([] if any(x["code"] == code for x in tops) else [me]))
        alt = alternatives(row, peers, rev, sc["score"]); alt["worth"] = worth([me] + alt["list"]); alt["me"] = me
    row.update(score=sc["score"], verdict=v); eps = {}
    for d, e in s["eps_s"].items(): eps.setdefault(d[:4], [None] * 4)[(int(d[5:7]) + 2) // 3 - 1] = e
    r = rev.get(code)
    return dict(code=code, name=row["name"], market=row["market"], industry=row["industry"], fin=fin, price=price, price_date=px[-1][0], change=px[-1][1] / px[-2][1] - 1,
        verdict=v, score=sc["score"], groups=[dict(key=k, name=GROUP_NAME[k], score=x) for k, x in sc["groups"].items()], features=sc["features"], odds=odds(sc["score"]), base_win=CAL["base_win"],
        flags=flags, restricted_checked=data.restricted() is not None, pro=pro, con=con, range=dict(lo=price * float(np.exp(-sd)), hi=price * float(np.exp(sd)), pct=sd), returns=rets,
        investment=investment(s, row, val, price, fin), cash=cash, cash_cmp=ccmp, structure=struct, balance=bal, compete=comp, season=season_section(s), months=month_returns(px), events=event_study(px), valuation=val, peg=peg_section(row, s["par_s"]), inst=institutions(code), volume=volume_section(px),
        eps={str(y): eps.get(str(y), [None] * 4) for y in s["years"]}, ttm=s["ttm"], quarters=s["quarters"][-12:], bal_hist=s["balance"][-12:],
        chart=dict(dates=[p[0] for p in px[-250:]], close=[p[2] for p in px[-250:]], ma20=ma(20), ma60=ma(60)),
        peers=[{k: x.get(k) for k in keep} for x in tops], peers_worth=ptop, self={k: row.get(k) for k in keep}, rank=rank, peer_count=len(peers),
        report=f"{row.get('year')}年第{row.get('season')}季" if row.get("season") else s["quarters"][-1]["q"], rev_month=f"{r['month']//12}年{r['month']%12+1}月" if r else None,
        alt=alt)


METRICS = [("score", "短期分數（0–100）", 1, "n0", "三項通過回測的訊號合成，越高代表短期條件越好。"), ("m1", "近一個月報酬", 1, "p", "過去一個月含息漲跌，不代表未來。"),
           ("y1", "近一年投資報酬率", 1, "p", "一年前買進、含股息，到現在賺多少。"), ("y3", "近三年投資報酬率", 1, "p", "三年前買進、含股息，到現在賺多少。"),
           ("eps", "近四季 EPS（元）", 1, "n2", "每一股賺多少錢。股價高低不同，不能單看它比貴便宜。"), ("roe", "股東權益報酬率 ROE", 1, "p", "股東每 100 元，一年幫你賺多少。"),
           ("nm", "淨利率", 1, "p", "賣 100 元真正賺進口袋多少。金融股不適用。"), ("cash", "獲利含金量", 1, "p", "本業收進的現金 ÷ 帳面獲利，超過 100% 較安心。金融股不適用。"),
           ("rev_yoy", "最新月營收年增率", 1, "p", "和去年同月比。"), ("bvps", "每股淨值（元）", 1, "n2", "公司清算時每股大約值多少。"), ("pb", "股價淨值比（倍）", -1, "n2", "股價是淨值的幾倍，越低越便宜。"),
           ("pe", "本益比（倍）", -1, "n1", "用現在獲利幾年回本，越低越便宜。虧損時沒有數字。"), ("peg", "本益成長比 PEG（倍）", -1, "n2", "本益比 ÷ 獲利成長率。小於 1 偏便宜，大於 2 偏貴；沒有成長或容易失真的不列。"), ("dy", "殖利率", 1, "y", "股息 ÷ 股價。"), ("debt", "負債比率", -1, "p", "越低越穩。金融股天生較高。")]


def compare(codes):
    with ThreadPoolExecutor(3) as p: rs = list(p.map(lambda c: analyze(c, False), codes))
    fin = any(r["fin"] for r in rs); table = []; vals = []
    for r in rs: vals.append(dict(score=r["score"], m1=r["returns"]["m1"], y1=r["returns"]["y1"], y3=r["returns"]["y3"], eps=r["ttm"]["eps"], roe=r["ttm"]["roe"], nm=r["self"]["nm"], cash=r["cash"]["ratio"],
        rev_yoy=r["self"]["rev_yoy"], bvps=r["self"]["bvps"], pb=r["self"]["pb"], pe=r["self"]["pe"], peg=r["peg"]["value"] if r["peg"]["trust"] else None, dy=r["self"]["dy"], debt=r["self"]["debt"]))
    for k, nm, sign, fmt, how in METRICS:
        v = [x[k] for x in vals]; have = [x for x in v if x is not None and not (k in ("pe", "pb") and x <= 0)]
        win = None if len(have) < 2 or (k == "debt" and fin) else next(i for i, x in enumerate(v) if x == (max(have) if sign > 0 else min(have)))
        table.append(dict(key=k, name=nm, fmt=fmt, how=how, values=v, win=win))
    order = sorted(range(len(rs)), key=lambda i: (-rs[i]["verdict"]["level"], -rs[i]["score"])); w = lambda k: next((rs[t["win"]]["name"] for t in table if t["key"] == k and t["win"] is not None), None)
    a, b = rs[order[0]], rs[order[1]]
    if a["verdict"]["level"] == 0: head = "這幾檔目前都不適合短期買進"
    elif a["verdict"]["level"] == b["verdict"]["level"] and a["score"] - b["score"] < 5: head = f"{a['name']}和{b['name']}短期條件差不多"
    elif a["score"] < max(r["score"] for r in rs): head = f"{a['name']}燈號較好，另有公司分數較高但有警訊"
    else: head = f"{a['name']}短期分數最高" + ("，但也只到觀望" if a["verdict"]["level"] == 1 else "")
    return dict(head=head, recommendation=worth(rs), answers=[dict(q="誰最會賺（ROE）", a=w("roe")), dict(q="誰的一年投資報酬率最高", a=w("y1")), dict(q="誰的每股淨值最高", a=w("bvps")), dict(q="誰相對淨值最便宜", a=w("pb"))],
                stocks=[{k: r[k] for k in ("code", "name", "industry", "price", "verdict", "score", "odds", "flags", "pro", "con", "volume", "inst", "investment")} for r in rs], table=table)


def method(): return {k: CAL[k] for k in ("tables", "spread", "n", "stocks", "first", "last", "cost", "base_win")}
