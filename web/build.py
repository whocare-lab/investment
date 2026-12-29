"""產生網站版：python web/build.py <輸出資料夾> [只做這些代號,逗號分隔]
抓全市場資料、算好每檔短期分數，並把 app/ 的畫面與分析程式轉成可在瀏覽器執行的靜態網站。"""
import datetime as dt, importlib.util, json, shutil, sys, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent; APP = HERE.parent / "app"
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(APP)); sys.stdout.reconfigure(encoding="utf-8")
import data, engine, rank
from neutral import COMMON_TEXT, ENGINE_TEXT, swap

_prices = data.prices


def closed(code, mk):
    """盤中價格還會變，台灣時間下午兩點前不採用當天資料。圖表與評分都經過這裡，才會一致。"""
    px = _prices(code, mk); now = dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))
    if px and now.hour < 14 and px[-1][0] >= now.date().isoformat(): px = px[:-1]
    if not px: raise data.DataError("查不到股價資料。")
    return px


data.prices = closed

# 公開網站採用中性說法，對照表在 app/neutral.py；下面是只有網站才需要的替換。
HTML_TEXT = COMMON_TEXT + [
    ("<title>2027《羊眉吐氣》股票戰情室</title>", '<title>2027《羊眉吐氣》股票戰情室</title><meta name="description" content="輸入台灣上市櫃股票，用白話看懂短期條件與財報。僅供研究。"><meta name="robots" content="noindex"><meta name="theme-color" content="#fdf6df">'),
    ('<h1>2027《羊眉吐氣》<span>股票戰情室</span></h1>', '<h1>2027《羊眉吐氣》<span>股票戰情室</span></h1><p class="sub" id="fresh" style="margin:-6px 0 10px">讀取資料中…</p>'),
    ("正在抓最新資料並分析", "正在分析"), ("通常 10 到 20 秒。當天第一次使用會久一點。", "通常幾秒鐘。第一次使用要下載分析程式，約需 10 到 30 秒。"),
    ('<main id="out" aria-live="polite"></main>', '<main id="out" aria-live="polite"></main><p class="sub" style="text-align:center;padding:0 16px 32px;margin:0">作者 GitHub：<a href="https://github.com/whocare-lab" target="_blank" rel="noopener" style="color:var(--accent)">whocare-lab</a></p>'),
    ("setInterval(()=>fetch('/api/ping').catch(()=>{}),60000);", ""),
    ("const demoData=()=>api('/api/analyze?q=2330');", "const demoData=()=>file('demo.json').then(parse).catch(()=>api('/api/analyze?q=2330'));")]


def pages(out, build):
    (out / "py").mkdir(parents=True, exist_ok=True)
    html = swap((APP / "index.html").read_text("utf-8"), HTML_TEXT); lines = html.split("\n"); i = [k for k, x in enumerate(lines) if x.startswith("async function api(u)")]
    if len(i) != 1: raise SystemExit("找不到 api 函式")
    lines[i[0]] = (HERE / "bridge.js").read_text("utf-8").replace("__BUILD__", build); (out / "index.html").write_text("\n".join(lines), "utf-8", newline="\n")
    (out / "py/engine.py").write_text(swap((APP / "engine.py").read_text("utf-8"), ENGINE_TEXT), "utf-8", newline="\n")
    for f in (HERE / "data.py", HERE / "webmain.py", APP / "calibration.json", APP / "calendar.json"): shutil.copy(f, out / "py")
    (out / ".nojekyll").write_text("")


def demo(out):
    """先算好台積電範例，開頁就能看，也不用掉訪客的查詢次數。失敗時不擋更新，網頁會改成當場分析。"""
    try:
        spec = importlib.util.spec_from_file_location("neutral_engine", out / "py/engine.py"); e = importlib.util.module_from_spec(spec); spec.loader.exec_module(e)
        (out / "demo.json").write_text(json.dumps(e.clean(e.analyze("2330")), ensure_ascii=False, separators=(",", ":")), "utf-8"); print("台積電範例完成")
    except Exception as x: (out / "demo.json").unlink(missing_ok=True); print("台積電範例這次沒做成：", x)


def patient(fn, enough, wait=(30, 60, 120)):
    """官方網站偶爾逾時或少給資料。等一下再試，最多四次；最後仍不完整就交給後面的檢查擋下。"""
    for w in (*wait, None):
        try: v = fn(); err = None
        except data.DataError as e: v, err = None, e
        if err is None and enough(v): return v
        if w is None: break
        print("資料不完整，", w, "秒後重試", flush=True); time.sleep(w)
    if err: raise err
    return v


def main():
    out = Path(sys.argv[1]); only = sys.argv[2].split(",") if len(sys.argv) > 2 else None; t0 = time.time()
    (out / "prices").mkdir(parents=True, exist_ok=True); m = patient(data.market, len); rev = patient(data.revenue_yoy, lambda v: len(v) >= 1500); bad = data.restricted()
    seasons = [k for k, v in Counter((x["year"], x["season"]) for x in m.values() if x.get("season")).items() if v > 50]; cf = {f"{y}_{s}": patient(lambda y=y, s=s: data.cashflows(y, s), lambda v: len(v) > 1000) for y, s in seasons}
    print("全市場", len(m), "營收", len(rev), "現金流", {k: len(v) for k, v in cf.items()}, "處置", None if bad is None else len(bad), round(time.time() - t0), "秒", flush=True)
    want = [x for x in m.values() if (x.get("price") and (only is None or x["code"] in only))]; quick, dates = {}, Counter()

    def one(x):
        for k in range(3):
            try: px = data.prices(x["code"], x["market"]); break
            except data.DataError: time.sleep(2 + 4 * k)
        else: return False
        c = list(zip(*px)); (out / f"prices/{x['code']}.json").write_text(json.dumps(dict(d=c[0], c=[round(v, 3) for v in c[1]], a=[round(v, 4) for v in c[2]], v=c[3]), separators=(",", ":")))
        dates[px[-1][0]] += 1; r = rev.get(x["code"]); q = engine.quick(dict(x, rev_yoy=r["yoy"][0] if r else None), rev)
        if q: q["score"] = round(q["score"], 6); quick[x["code"]] = q
        return True
    with ThreadPoolExecutor(8) as p: ok = list(p.map(one, want))
    print("股價", sum(ok), "/", len(want), "評分", len(quick), "日期", dates.most_common(3), round(time.time() - t0), "秒")
    if sum(ok) < len(want) * .9 or len(rev) < 1500 or not all(len(v) > 1000 for v in cf.values()): raise SystemExit("資料不完整，保留網站上原本的版本。")
    neutral = lambda s: next((b for a, b in ENGINE_TEXT if a == s), s)
    for q in quick.values(): q["verdict"]["title"] = neutral(q["verdict"]["title"])
    build = dt.datetime.now().strftime("%Y%m%d%H%M")
    (out / "market.json").write_text(json.dumps(engine.clean(dict(market=m, rev=rev, cf=cf, restricted=bad, quick=quick, price_date=dates.most_common(1)[0][0], build=build)), ensure_ascii=False, separators=(",", ":")), "utf-8")
    rank.build(out, m, quick, dates.most_common(1)[0][0], engine.CAL["base_win"]); pages(out, build); demo(out); print("完成", round(sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6, 1), "MB", round(time.time() - t0), "秒")


if __name__ == "__main__": main()
