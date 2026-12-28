"""抓回測用歷史資料。三個來源同時進行，已抓過的不重抓。
樣本由「2021 年底當時存在的公司」隨機抽出，降低只挑到倖存者的偏差。"""
import json, random, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

sys.stdout.reconfigure(encoding="utf-8")
OUT = Path(sys.argv[1]); OUT.mkdir(parents=True, exist_ok=True)
H = {"User-Agent": "Mozilla/5.0"}
months = [(y, m) for y in range(2021, 2027) for m in range(1, 13) if (2021, 8) <= (y, m) <= (2026, 11)]
num = lambda s: float(s.replace(",", "")) if re.fullmatch(r"-?[\d,]+(\.\d+)?", s.strip()) else None


def revenue(job):
    mk, y, m = job
    f = OUT / f"rev_{mk}_{y}_{m}.json"
    if f.exists(): return True
    for host in ("mopsov", "mops"):
        for _ in range(2):
            try:
                r = requests.get(f"https://{host}.twse.com.tw/nas/t21/{mk}/t21sc03_{y-1911}_{m}_0.html", headers=H, timeout=25)
                t = r.content.decode("big5", "ignore")
                rows = {}
                for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S | re.I):
                    c = [re.sub(r"<[^>]+>|&nbsp;", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
                    if len(c) >= 7 and re.fullmatch(r"\d{4}", c[0]): rows[c[0]] = [num(c[2]), num(c[4])]
                if len(rows) > 300:
                    f.write_text(json.dumps(rows)); return True
            except requests.RequestException: pass
            time.sleep(1)
    return False


def price(job):
    sid, sfx = job
    f = OUT / f"px_{sid}.json"
    if f.exists(): return True
    for _ in range(3):
        try:
            r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{sid}.{sfx}",
                             params=dict(period1=1609459200, period2=int(time.time()), interval="1d"), headers=H, timeout=25)
            if r.status_code == 404: return None
            q = r.json()["chart"]["result"][0]; i = q["indicators"]
            rows = [[time.strftime("%Y-%m-%d", time.gmtime(t + 28800)), c, a, v] for t, c, a, v in
                    zip(q["timestamp"], i["quote"][0]["close"], i["adjclose"][0]["adjclose"], i["quote"][0]["volume"]) if c and a]
            f.write_text(json.dumps(rows)); return True
        except Exception: time.sleep(1.5)
    return False


def inst(sid):
    f = OUT / f"inst_{sid}.json"
    if f.exists(): return True
    try:
        r = requests.get("https://api.finmindtrade.com/api/v4/data", headers=H, timeout=40,
                         params=dict(dataset="TaiwanStockInstitutionalInvestorsBuySell", data_id=sid, start_date="2021-10-01"))
        d = {}
        for x in r.json()["data"]:
            k = {"Foreign_Investor": 0, "Investment_Trust": 1}.get(x["name"])
            if k is not None: d.setdefault(x["date"], [0, 0])[k] += x["buy"] - x["sell"]
        f.write_text(json.dumps(d)); return True
    except Exception: return False


t0 = time.time()
base = [("sii", 2021, 12), ("otc", 2021, 12)]
print("base", [revenue(b) for b in base])
univ = [(s, "TW" if mk == "sii" else "TWO") for mk, y, m in base for s in json.loads((OUT / f"rev_{mk}_{y}_{m}.json").read_text())]
random.Random(168).shuffle(univ); univ = univ[:360]
(OUT / "universe.json").write_text(json.dumps(univ))


def prices_then_inst():
    with ThreadPoolExecutor(6) as p: res = list(p.map(price, univ))
    print("price ok", res.count(True), "404", res.count(None), "fail", res.count(False), round(time.time() - t0), "s")
    liquid = []
    for s, _ in univ:
        f = OUT / f"px_{s}.json"
        if f.exists():
            w = [c * (v or 0) for d, c, a, v in json.loads(f.read_text()) if "2021-07" <= d < "2022-01"]
            if w and sorted(w)[len(w) // 2] > 2e7: liquid.append(s)
    pick = liquid[:120]
    with ThreadPoolExecutor(4) as p: r2 = list(p.map(inst, pick))
    print("liquid", len(liquid), "inst ok", r2.count(True), "/", len(pick), round(time.time() - t0), "s")


th = threading.Thread(target=prices_then_inst); th.start()
with ThreadPoolExecutor(4) as p: rr = list(p.map(revenue, [(mk, y, m) for y, m in months for mk in ("sii", "otc")]))
print("rev ok", rr.count(True), "/", len(rr), round(time.time() - t0), "s")
th.join()
