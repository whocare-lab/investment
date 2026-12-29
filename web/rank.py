"""法人排行與條件篩選的資料：全市場三大法人買賣超（證交所、櫃買中心）加上當天算好的短期分數。
每天的原始數字存進 flow.json，下次更新從網站讀回來，只補缺的日期；任一來源連不上都不擋每日更新。"""
import json, time
import requests

SITE = "https://whocare-lab.github.io/investment/"; H = {"User-Agent": "Mozilla/5.0"}; DAYS = 11
num = lambda s: int(str(s).replace(",", "").strip() or 0)


def parse(rows, f, t, d, total):
    """{代號: [外資, 投信, 自營商]}，單位是股。三項相加要等於官方合計，對不上代表欄位改了，整批不用。"""
    out, bad = {}, 0
    for r in rows:
        v = [sum(num(r[i]) for i in f), num(r[t]), num(r[d])]; bad += sum(v) != num(r[total]); out[r[0].strip()] = v
    if len(out) < 300 or bad > len(out) * .01: raise ValueError(f"法人資料欄位不符（{len(out)} 檔，{bad} 檔加總不合）")
    return out


def listed(day):
    j = requests.get("https://www.twse.com.tw/rwd/zh/fund/T86", params=dict(date=day.replace("-", ""), selectType="ALLBUT0999", response="json"), headers=H, timeout=30).json()
    if j.get("stat") != "OK" or j.get("date") != day.replace("-", ""): return None
    return parse(j["data"], (4, 7), 10, 11, 18)


def otc(day):
    j = requests.get("https://www.tpex.org.tw/www/zh-tw/insti/dailyTrade", params=dict(type="Daily", sect="EW", date=day.replace("-", "/"), response="json"), headers=H, timeout=30).json()
    if str(j.get("date")) != day.replace("-", ""): return None
    t = j["tables"][0]["data"]; return parse(t, (10,), 13, 22, 23) if t else None


def collect(old, days, sources=(("L", listed), ("O", otc)), pause=3):
    """補齊 days 內缺少的日期。同一來源連續失敗兩次就先跳過，等下次更新再補。"""
    flow = {d: dict(old.get(d, {})) for d in days}
    for k, fn in sources:
        fails = 0
        for d in reversed(days):
            if flow[d].get(k) or fails >= 2: continue
            try: v = fn(d); fails = 0
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as e: v = None; fails += 1; print("法人", k, d, type(e).__name__, str(e)[:80], flush=True)
            if v: flow[d][k] = v
            time.sleep(pause)
    return flow


def table(flow, market, quick, prices):
    """每檔一列。one、five：[外資, 投信, 自營商]（張）；ir：[外資, 投信, 自營商, 合計] 最新一日相對前 10 日（不含當日）絕對值均量的有號倍數。"""
    have = [d for d in sorted(flow) if flow[d].get("L")]
    if not have: raise ValueError("沒有法人資料")
    last = have[-1]; all_days = sorted(flow)[-DAYS:] if sorted(flow)[-1] == last else [d for d in sorted(flow) if d <= last][-DAYS:]
    days = all_days[-5:]; prev10 = all_days[:-1]
    full = {k: len(days) == 5 and all(flow[d].get(k) for d in days) for k in "LO"}
    ten = {k: len(all_days) == DAYS and all(flow[d].get(k) for d in all_days) for k in "LO"}; rows = []
    for c, x in market.items():
        k = "L" if x["market"] == "上市" else "O"; q = quick.get(c); px = prices(c)
        if not px or not x.get("price"): continue
        one = [round(v / 1000) for v in flow[last][k].get(c, (0, 0, 0))] if flow[last].get(k) else None
        five = [round(sum(flow[d][k].get(c, (0, 0, 0))[i] for d in days) / 1000) for i in range(3)] if full[k] else None
        ir = None
        if ten[k]:
            t0 = flow[last][k].get(c, (0, 0, 0)); t4 = (*t0, sum(t0))
            p4 = [(*z, sum(z)) for d in prev10 for z in (flow[d][k].get(c, (0, 0, 0)),)]
            ir = [round(t4[i] / avg, 2) if (avg := sum(abs(r[i]) for r in p4) / 10) > 0 else None for i in range(4)]
        v = px["v"]; base = sum(z or 0 for z in v[-11:-1]) / 10 if len(v) > 10 else 0
        rows.append(dict(c=c, n=x["name"], m=x["market"], p=px["c"][-1], g=round(px["c"][-1] / px["c"][-2] - 1, 4) if len(px["c"]) > 1 else None, one=one, five=five, ir=ir, vr=round((v[-1] or 0) / base, 2) if base else None,
                         s=round(q["score"], 1) if q else None, l=q["verdict"]["light"] if q else None, w=round(q["win"], 3) if q else None, y=round(q["rev_yoy"], 4) if q and q["rev_yoy"] is not None else None, e=x.get("eps")))
    return dict(date=last, days=days, otc=bool(flow[last].get("O")), five=full, ten=ten, rows=rows)


def build(out, market, quick, price_date, base_win):
    live = lambda f: requests.get(SITE + f, headers=H, timeout=30).json()
    try:
        try: old = live("flow.json")
        except (requests.RequestException, ValueError): old = {}
        def prices(c):
            f = out / f"prices/{c}.json"; return json.loads(f.read_text()) if f.exists() else None
        days = prices("2330")["d"][-DAYS - 1:]; flow = collect(collect(old, days), days); r = dict(table(flow, market, quick, prices), price_date=price_date, base=base_win)
        dump = lambda f, v: (out / f).write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")), "utf-8")
        dump("flow.json", flow); dump("rank.json", r); print("法人排行", r["date"], len(r["rows"]), "檔，上櫃", r["otc"], "五日", r["five"], "十日", r["ten"], flush=True)
    except Exception as e:
        print("法人排行這次沒做成，沿用網站上的版本：", e, flush=True)
        for f in ("flow.json", "rank.json"):
            try: (out / f).write_text(json.dumps(live(f), ensure_ascii=False, separators=(",", ":")), "utf-8")
            except (requests.RequestException, ValueError): pass
