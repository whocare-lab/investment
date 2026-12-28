"""資料層：向證交所、櫃買中心、公開資訊觀測站、FinMind、Yahoo 抓公開資料並快取。"""
import datetime as dt
import hashlib, json, os, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import requests

ROOT = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent.parent
CACHE = Path(os.environ.get("WARROOM_CACHE", ROOT / "data_cache")); CACHE.mkdir(parents=True, exist_ok=True)
H = {"User-Agent": "Mozilla/5.0"}
HOUR = 3600
INDUSTRY = {"01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織纖維", "05": "電機機械", "06": "電器電纜", "08": "玻璃陶瓷", "09": "造紙",
            "10": "鋼鐵", "11": "橡膠", "12": "汽車", "14": "建材營造", "15": "航運", "16": "觀光餐旅", "17": "金融保險", "18": "貿易百貨",
            "20": "其他", "21": "化學", "22": "生技醫療", "23": "油電燃氣", "24": "半導體", "25": "電腦及週邊", "26": "光電", "27": "通信網路",
            "28": "電子零組件", "29": "電子通路", "30": "資訊服務", "31": "其他電子", "32": "文化創意", "33": "農業科技", "35": "綠能環保",
            "36": "數位雲端", "37": "運動休閒", "38": "居家生活"}
_locks, _guard = {}, threading.Lock()


class DataError(Exception):
    """可以直接顯示給使用者看的錯誤。"""


def num(x):
    try: return float(str(x).replace(",", "").strip())
    except ValueError: return None


def cached(key, ttl, fn):
    """磁碟快取。過期但重抓失敗時沿用舊資料。"""
    f = CACHE / (hashlib.md5(key.encode()).hexdigest()[:16] + ".json")  # 檔名要短，避免超過 Windows 路徑長度上限
    with _guard: lock = _locks.setdefault(key, threading.Lock())
    with lock:
        if f.exists() and (ttl is None or time.time() - f.stat().st_mtime < ttl):
            try: return json.loads(f.read_text("utf-8"))
            except ValueError: pass
        try: v = fn()
        except (requests.RequestException, ValueError, KeyError, TypeError, DataError) as e:
            if f.exists(): return json.loads(f.read_text("utf-8"))
            raise e if isinstance(e, DataError) else DataError("資料來源暫時連不上，請稍後再試。") from e
        try: tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(v, ensure_ascii=False), "utf-8"); tmp.replace(f)
        except OSError: pass  # 存不了快取不影響分析
        return v


def _json(url, **params):
    for i in range(3):
        try:
            r = requests.get(url, params=params or None, headers=H, timeout=30); r.encoding = "utf-8"
            r.raise_for_status(); return r.json()
        except (requests.RequestException, ValueError):
            if i == 2: raise
            time.sleep(1)


# ---------- 全市場 ----------
def _find(row, *parts, start=None):
    for k, v in row.items():
        if all(p in k for p in parts) and (start is None or k.startswith(start)):
            n = num(v)
            if n is not None: return n


def _code(r): return r.get("公司代號") or r.get("SecuritiesCompanyCode") or r.get("Code")


def _build_market():
    T, O = "https://openapi.twse.com.tw/v1/", "https://www.tpex.org.tw/openapi/v1/"
    urls = {"L": T + "opendata/t187ap03_L", "O": O + "mopsfin_t187ap03_O", "Lpe": T + "exchangeReport/BWIBBU_ALL", "Ope": O + "tpex_mainboard_peratio_analysis",
            "Lpx": T + "exchangeReport/STOCK_DAY_ALL", "Opx": O + "tpex_mainboard_quotes"}
    for k in ("ci", "basi", "bd", "fh", "ins", "mim"):
        for n in ("06", "07"):
            urls[f"L{n}{k}"] = T + f"opendata/t187ap{n}_L_{k}"; urls[f"O{n}{k}"] = O + f"mopsfin_t187ap{n}_O_{k}"
    optional = {k for k in urls if not k.endswith("ci") and len(k) > 3}

    def get(kv):
        try: return kv[0], _json(kv[1])
        except (requests.RequestException, ValueError):
            if kv[0] in optional: return kv[0], []
            raise
    with ThreadPoolExecutor(6) as p: d = dict(p.map(get, urls.items()))
    m = {}
    for mk in "LO":
        for r in d[mk]:
            c = _code(r); ind = r.get("產業別") or r.get("SecuritiesIndustryCode")
            m[c] = dict(code=c, name=(r.get("公司簡稱") or r.get("CompanyAbbreviation") or "").strip(), full=r.get("公司名稱") or r.get("CompanyName"),
                        market="上市" if mk == "L" else "上櫃", ind=ind, industry=INDUSTRY.get(ind, "其他"),
                        shares=num(r.get("已發行普通股數或TDR原股發行股數") or r.get("IssueShares")))
        for r in d[mk + "pe"]:
            if (x := m.get(_code(r))): x.update(pe=num(r.get("PEratio") or r.get("PriceEarningRatio")), pb=num(r.get("PBratio") or r.get("PriceBookRatio")),
                                                dy=num(r.get("DividendYield") or r.get("YieldRatio")))
        for r in d[mk + "px"]:
            if (x := m.get(_code(r))):
                x.update(price=num(r.get("ClosingPrice") or r.get("Close")), turnover=num(r.get("TradeValue") or r.get("TransactionAmount")))
        for k in ("ci", "basi", "bd", "fh", "ins", "mim"):
            for r in d[f"{mk}06{k}"]:
                if not (x := m.get(_code(r))): continue
                ni = _find(r, "歸屬於母公司業主", start="淨利"); rev = num(r.get("營業收入")) if k == "ci" else None
                x.update(eps=_find(r, "基本每股盈餘"), ni=ni, rev=rev, season=int(num(r.get("季別") or r.get("Season")) or 0),
                         year=int(num(r.get("年度") or r.get("Year")) or 0) + 1911)
                if rev and rev > 0:
                    g, o, n = _find(r, "營業毛利（毛損）"), _find(r, "營業利益"), _find(r, start="本期淨利")
                    x.update(gm=g / rev if g is not None else None, om=o / rev if o is not None else None, nm=n / rev if n is not None else None)
            for r in d[f"{mk}07{k}"]:
                if not (x := m.get(_code(r))): continue
                a, l, e = _find(r, start="資產總"), _find(r, start="負債總"), _find(r, start="歸屬於母公司業主")
                x.update(bvps=_find(r, "每股參考淨值"), debt=l / a if a and l is not None else None)
                if e and e > 0 and x.get("ni") is not None and x.get("season"): x["roe"] = x["ni"] / e * 4 / x["season"]
    for x in m.values():
        if x.get("price") and x.get("shares"): x["mcap"] = x["price"] * x["shares"]
    if len(m) < 1500: raise DataError("全市場名單不完整，請稍後再試。")
    return m


def market(): return cached("market_v1", 4 * HOUR, _build_market)


def _rev_page(job):
    """公開資訊觀測站單月營收總表；_0 為本國公司，_1 為外國公司（KY）。"""
    y, m, mk, kind = job
    def go():
        r = requests.get(f"https://mopsov.twse.com.tw/nas/t21/{mk}/t21sc03_{y-1911}_{m}_{kind}.html", headers=H, timeout=30); r.raise_for_status()
        out = {}
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", r.content.decode("big5", "ignore"), re.S | re.I):
            c = [re.sub(r"<[^>]+>|&nbsp;", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
            if len(c) >= 7 and re.fullmatch(r"\d{4}", c[0]): out[c[0]] = [num(c[2]), num(c[4])]
        return out
    final = dt.date.today() > dt.date(y + m // 12, m % 12 + 1, 20)
    try: return y * 12 + m - 1, cached(f"rev_{y}_{m}_{mk}_{kind}_{'final' if final else 'live'}", None if final else 6 * HOUR, go)
    except DataError: return y * 12 + m - 1, {}


def revenue_yoy():
    """{代號: [最新月年增率, 前一月, ...共6個月]} 與最新月份。"""
    t = dt.date.today(); now = t.year * 12 + t.month - 1
    jobs = [(k // 12, k % 12 + 1, mk, kind) for k in range(now - 7, now) for mk in ("sii", "otc") for kind in (0, 1)]
    with ThreadPoolExecutor(4) as p: pages = list(p.map(_rev_page, jobs))
    by = {}
    for k, page in pages:
        for c, v in page.items(): by.setdefault(c, {})[k] = v
    out = {}
    for c, d in by.items():
        last = max(d)
        if last < now - 2: continue
        out[c] = dict(month=last, yoy=[(d[k][0] / d[k][1] - 1) if k in d and d[k][0] and d[k][1] and d[k][1] > 0 else None for k in range(last, last - 6, -1)])
    return out


def cashflows(year, season):
    """全市場現金流量表（年初至該季累計，千元）：{代號: 營業活動現金流}。抓不到回傳空字典。"""
    def go():
        out = {}
        for mk in ("sii", "otc"):
            r = requests.post("https://mopsov.twse.com.tw/mops/web/ajax_t163sb20", headers=H, timeout=40, data=dict(encodeURIComponent=1, step=1, firstin=1, off=1,
                              isQuery="Y", TYPEK=mk, year=year - 1911, season=f"{season:02d}")); r.raise_for_status(); r.encoding = "utf-8"
            for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
                c = [re.sub(r"<[^>]+>|&nbsp;", "", x).strip() for x in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)]
                if len(c) >= 5 and re.fullmatch(r"\d{4}", c[0]) and num(c[2]) is not None: out[c[0]] = num(c[2])
        if len(out) < 1000: raise DataError("現金流總表不完整。")
        return out
    try: return cached(f"cf_{year}_{season}", 24 * HOUR, go)
    except DataError: return {}


def restricted():
    """處置股票（交易受限制）名單；抓不到時回傳 None，讓畫面說明未檢查。"""
    def go():
        a = _json("https://openapi.twse.com.tw/v1/announcement/punish"); b = _json("https://www.tpex.org.tw/openapi/v1/tpex_disposal_information")
        out = {}
        for r in a + b:
            c = r.get("Code") or r.get("SecuritiesCompanyCode"); per = r.get("DispositionPeriod") or ""
            z = re.findall(r"(\d{3})/?(\d{2})/?(\d{2})", per)
            if c and z: out[c] = max(out.get(c, ""), "%d-%s-%s" % (int(z[-1][0]) + 1911, z[-1][1], z[-1][2]))
        return out
    try: return cached("restricted", 6 * HOUR, go)
    except DataError: return None


# ---------- 個股 ----------
def prices(code, mk):
    def go():
        r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{code}.{'TW' if mk == '上市' else 'TWO'}", headers=H, timeout=25,
                         params=dict(period1=int(time.time()) - 86400 * 1470, period2=int(time.time()), interval="1d"))
        r.raise_for_status(); q = r.json()["chart"]["result"][0]; i = q["indicators"]
        rows = [[time.strftime("%Y-%m-%d", time.gmtime(t + 28800)), c, a, v or 0] for t, c, a, v in
                zip(q["timestamp"], i["quote"][0]["close"], i["adjclose"][0]["adjclose"], i["quote"][0]["volume"]) if c and a]
        if not rows: raise DataError("查不到股價資料。")
        return rows
    return cached(f"px_{code}", 2 * HOUR, go)


def finmind(ds, code, start, ttl=20 * HOUR):
    def go():
        p = dict(dataset=ds, data_id=code, start_date=start)
        if os.environ.get("FINMIND_TOKEN"): p["token"] = os.environ["FINMIND_TOKEN"]
        r = requests.get("https://api.finmindtrade.com/api/v4/data", params=p, headers=H, timeout=40)
        if r.status_code in (402, 429): raise DataError("財報資料來源每小時有查詢上限，現在已用完，請約一小時後再查新股票（查過的股票不受影響）。")
        r.raise_for_status(); return r.json()["data"]
    return cached(f"fm_{ds}_{code}_{start}", ttl, go)
