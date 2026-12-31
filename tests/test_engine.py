"""python tests/test_engine.py [回測資料夾]  — 不需網路。"""
import datetime as dt, json, os, sys, tempfile, unittest
from pathlib import Path
import numpy as np
os.environ.setdefault("WARROOM_CACHE", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import data, engine
HIST = Path(sys.argv.pop(1)) if len(sys.argv) > 1 and Path(sys.argv[1]).is_dir() else None
data.restricted = lambda: {}
TODAY = dt.date.today().isoformat()
S = lambda n, o, f=None: dict(ttm=dict(ni=n, ocf=o, fcf=f, eps=1))


class T(unittest.TestCase):
    def test_investment(self):
        b = dict(date="2026-09-30", equity=90, debt=30, cash=20)
        s = dict(ttm=dict(eps=5, ni=16, roe=.16, ocf=25, fcf=15),
                 b=b, old=dict(b, equity=70), quarters=[dict(date=b["date"])],
                 struct=[dict(pre_amt=20, op_amt=18)])
        val = dict(pe=dict(band=[10, 15, 20]), pb=dict(band=[1, 2, 3], focus=False))
        def calc(fin=False):
            return engine.investment(s, dict(bvps=20, mcap=120), val, 60, fin)
        a = calc()
        self.assertEqual(a["values"], [50, 75, 100])
        self.assertAlmostEqual(a["margin"], .2)
        self.assertAlmostEqual(a["roic"], .16)
        self.assertEqual((a["capex"], a["debt_weight"]), (10, .2))
        self.assertEqual((calc(True)["margin"], calc(True)["roic"]), (-.5, None))
        s["ttm"]["eps"] = -1
        self.assertEqual(calc()["key"], "pb")
        val["pb"]["band"] = None
        s["old"] = None
        self.assertIsNone(calc()["margin"])
        self.assertIsNone(calc()["roic"])

    def test_peg(self):
        ds = [f"{y}-{m}" for y in range(2022, 2027) for m in ("03-31", "06-30", "09-30", "12-31")]
        f = lambda a, pe=20, ind="24": engine.peg_section(dict(pe=pe, ind=ind), {d: a[i // 4] for i, d in enumerate(ds)})
        r = f([9, 100, 120, 144, 172.8]); self.assertEqual((round(r["value"], 2), r["tone"], r["trust"]), (1.0, "ok", True))
        self.assertAlmostEqual(f([9, 100, 100, 100, 133.1], 5)["growth"], .1); self.assertEqual(f([9, 100, 100, 100, 133.1], 5)["tone"], "good"); self.assertEqual(f([9, 100, 120, 144, 172.8], 50)["tone"], "warn")
        self.assertEqual([f(*x)["label"] for x in (([9, 9, 9, 100, 90],), ([9, 9, 9, 9, -1], None), ([9, -5, -5, -5, 90],), ([9, 10, 20, 40, 80],), ([9, 100, 120, 144, 172.8], 20, "17"), ([9, 100, 100, 100, 101],))], ["沒有成長", "不適用", "不適用", "成長太快", "僅供參考", "成長很慢"])

    def test_rank(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web")); import rank
        rows = [[str(1000 + i), "x", "1,000", "2,000", "-500", "2,500"] for i in range(400)]
        self.assertEqual(rank.parse(rows, (2,), 3, 4, 5)["1000"], [1000, 2000, -500])
        with self.assertRaises(ValueError): rank.parse(rows, (2,), 3, 3, 5)
        days = [f"2026-12-0{i}" for i in range(1, 7)]; seen = []
        def down(d): seen.append(d); raise ValueError("x")
        flow = rank.collect({days[0]: {"L": {"1": [9, 9, 9]}}}, days, (("L", lambda d: None if d == days[-1] else {"1": [1000, 2000, -500], "2": [0, 0, 0]}), ("O", down)), 0)
        self.assertEqual((flow[days[0]]["L"], seen), ({"1": [9, 9, 9]}, days[:-3:-1]))
        m = {"1": dict(name="a", market="上市", price=5, eps=1), "2": dict(name="b", market="上櫃", price=5)}
        r = rank.table(flow, m, {}, lambda c: dict(c=[4, 5], v=[1000] * 10 + [2000]))
        self.assertEqual((r["date"], r["otc"], r["five"], r["days"]), (days[4], False, {"L": True, "O": False}, days[:5])); a, b = r["rows"]
        self.assertEqual((a["one"], a["five"], a["vr"], a["g"], b["one"]), ([1, 2, 0], [4, 8, -2], 2.0, .25, None))

    def test_volume_excludes_today(self):
        px = [(f"d{i}", 10, 10, 1000 * v) for i, v in enumerate([100, 100, 100, 200, 200, 200, 200, 200, 200, 200, 300])]; v = engine.volume_section(px)
        self.assertEqual((v["last"], v["avg7"], v["avg10"], v["r7"]), (300, 200, 170, 1.5)); self.assertIsNone(engine.volume_section(px[:10]))

    def test_institutions(self):
        old = data.finmind; row = lambda d, n, b, s: dict(date=d, name=n, buy=b * 1000, sell=s * 1000)
        data.finmind = lambda *a: [x for i in range(6) for x in (row(f"2026-12-0{i+1}", "Foreign_Investor", 10, 0 if i > 2 else 30), row(f"2026-12-0{i+1}", "Dealer_self", 1, 0), row(f"2026-12-0{i+1}", "Dealer_Hedging", 0, 2))]
        try: r = engine.institutions("1")
        finally: data.finmind = old
        self.assertEqual((r["cols"], r["total"], r["run"]), ([1, 5], [9, -15], 3)); self.assertEqual(r["rows"][2]["values"], [-1, -5])

    def test_quarterly_cashflow(self):
        cf = {f"2025-{m}": {"X": v} for m, v in (("03-31", 10), ("06-30", 25), ("09-30", 20), ("12-31", 60))}
        self.assertEqual(list(engine.single_quarters(cf, "X").values()), [10, 15, -5, 40])
        del cf["2025-06-30"]; self.assertIsNone(engine.single_quarters(cf, "X")["2025-09-30"])

    def test_last4_needs_consecutive(self):
        d = {"2025-03-31": 1, "2025-06-30": 2, "2025-09-30": 3, "2025-12-31": 4}; self.assertEqual(engine.last4(d), 10)
        d = {"2024-12-31": 1, "2025-06-30": 2, "2025-09-30": 3, "2025-12-31": 4}; self.assertIsNone(engine.last4(d))

    def test_cash_tones(self):
        for n, o, tone in ((100, 120, "good"), (100, 70, "ok"), (100, 30, "warn"), (100, -5, "bad"), (-10, -5, "bad"), (-10, 5, "warn")):
            self.assertEqual(engine.cash_section(S(n, o), False, "24")["tone"], tone)
        self.assertIsNone(engine.cash_section(S(100, -5), True, "17")["ratio"])

    def test_verdict_and_flags(self):
        lv = lambda s, k: engine.verdict(s, ["x"] * k)["level"]
        self.assertEqual([lv(60, 0), lv(60, 1), lv(60, 2), lv(50, 0), lv(50, 1), lv(44.9, 0)], [2, 1, 0, 1, 0, 0])
        self.assertEqual(engine.risk_flags(dict(code="1", eps=1), 1e9, TODAY), [])
        self.assertEqual(len(engine.risk_flags(dict(code="1", eps=-1), 1e6, "2020-01-01")), 3)

    def test_odds_edges(self):
        self.assertEqual([engine.odds(x)["lo"] for x in (0, 35, 54.9, 65, 100)], [0, 35, 45, 65, 65])

    def test_next_dates(self):
        f = lambda *d: [x["date"] for x in engine.next_dates(dt.date(*d))]
        self.assertEqual(f(2026, 12, 28), ["2027-01-20", "2027-01-10", "2026-12-31"])
        self.assertEqual(f(2026, 7, 1), ["2026-07-15", "2026-07-10", "2026-07-31"]); self.assertEqual(f(2026, 7, 15)[0], "2026-07-15")

    def test_worth(self):
        g = lambda *a: engine.worth([dict(code=str(i), name=f"股{i}", score=s, verdict=engine.verdict(s, ["x"] * k)) for i, (s, k) in enumerate(a)])
        self.assertEqual((g((60, 0), (70, 0), (50, 0))["codes"], g((60, 0), (62, 0))["codes"]), (["1"], ["1", "0"]))
        self.assertEqual(g((60, 0), (80, 1))["codes"], ["0"])  # 有警訊的高分股不能勝過綠燈
        self.assertEqual((g((30, 0), (40, 0))["light"], g((30, 0), (40, 0))["codes"], g((50, 0), (30, 0))["light"]), ("red", [], "yellow")); self.assertIsNone(g((60, 0)))

        self.assertEqual(g((60, 0), (64, 0), (61, 0))["codes"], ["1", "2", "0"])
        self.assertEqual(g((60, 0), (65, 0), (85, 1))["codes"], ["1"])

    def test_structure(self):
        x = dict(rev=100, cost=.6, opex=.2, op=.2, other=.0, tax=.04, net=.16, turn=.8, lev=1.5); g = lambda a, b=None: engine.structure_section(dict(struct=[a, b]))
        self.assertEqual(g(x)["tone"], "good"); self.assertEqual(g(dict(x, op=-.1, other=.3))["tone"], "bad"); self.assertEqual(g(dict(x, op=.1, other=.1))["title"], "獲利有不少來自業外")
        self.assertIn("變薄", g(dict(x, op=.1), x)["title"]); self.assertIn("借錢", g(dict(x, lev=4))["kind"]); self.assertIsNone(g(None))

    def test_institutions_surge(self):
        old = data.finmind; row = lambda d, n, b, s: dict(date=d, name=n, buy=b * 1000, sell=s * 1000)
        # 10 個基準交易日（外資每日進出 ±100 張，投信 ±20 張，自營商 0 張）+ 第 11 日外資爆買 +250、投信爆賣 -50、自營商 +10
        recs = []
        for i in range(10):
            d = f"2026-11-{i+1:02d}"
            recs.append(row(d, "Foreign_Investor", 100 if i % 2 == 0 else 0, 0 if i % 2 == 0 else 100))
            recs.append(row(d, "Investment_Trust", 20 if i % 2 == 0 else 0, 0 if i % 2 == 0 else 20))
            recs.append(row(d, "Dealer_self", 0, 0))
        recs += [row("2026-11-11", "Foreign_Investor", 250, 0), row("2026-11-11", "Investment_Trust", 0, 50), row("2026-11-11", "Dealer_self", 10, 0)]
        data.finmind = lambda *a: recs
        try: r = engine.institutions("1")
        finally: data.finmind = old
        by = {x["key"]: x for x in r["rows"]}
        self.assertEqual((by["foreign"]["avg10"], by["foreign"]["ratio"], by["foreign"]["surge"]), (100.0, 2.5, "buy"))
        self.assertEqual((by["trust"]["avg10"], by["trust"]["ratio"], by["trust"]["surge"]), (20.0, 2.5, "sell"))
        self.assertEqual((by["dealer"]["avg10"], by["dealer"]["ratio"], by["dealer"]["surge"]), (0.0, None, None))
        # 合計基準前 10 日每日為 +120 或 -120 -> 絕對值均量 120；最新一日合計 +210 -> 1.75x 買超
        self.assertAlmostEqual(r["total_avg10"], 120.0); self.assertAlmostEqual(r["total_ratio"], 1.75); self.assertEqual(r["total_surge"], "buy")

    def test_rank_10day_surge(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "web")); import rank
        days = [f"2026-11-{i+1:02d}" for i in range(11)]
        flow = {d: {"L": {"1": [100000 if i % 2 == 0 else -100000, 20000, 0]}} for i, d in enumerate(days[:-1])}
        flow[days[-1]] = {"L": {"1": [250000, -50000, 10000]}}
        m = {"1": dict(name="a", market="上市", price=10, eps=1)}
        r = rank.table(flow, m, {}, lambda c: dict(c=[9, 10], v=[1000] * 11))
        self.assertEqual(r["ten"], {"L": True, "O": False}); self.assertEqual(r["five"], {"L": True, "O": False})
        # 外資 +2.5x、投信 -2.5x、自營商前 10 日為 0 -> None、合計前 10 日均為 (120k*5 + 80k*5)/10 = 100k，最新合計 210k -> +2.1x
        self.assertEqual(r["rows"][0]["ir"], [2.5, -2.5, None, 2.1])

    def test_event_study(self):
        # 建立連續約 3.5 年的工作日序列，每年 6 月中模擬除息（close 調降 5%，adj 平滑上升）
        px, d, adj, factor = [], dt.date(2023, 1, 2), 100.0, 0.85
        ex_targets = {"2023-06-15", "2024-06-17", "2025-06-16", "2026-06-15"}
        while d <= dt.date(2026, 10, 30):
            if d.weekday() < 5:
                iso = d.isoformat()
                if iso in ex_targets: factor *= 1.05
                adj *= 1.001
                px.append([iso, round(adj / factor, 4), round(adj, 4), 1000000])
            d += dt.timedelta(days=1)
        ev = engine.event_study(px)
        self.assertIsNotNone(ev)
        by = {r["key"]: r for r in ev["rows"]}
        self.assertEqual(by["exdiv"]["count"], 4)
        self.assertEqual(by["exdiv"]["dates"], sorted(ex_targets))
        self.assertGreaterEqual(by["report"]["count"], 12)
        self.assertGreaterEqual(by["revenue"]["count"], 40)
        # 每天 +0.1% 固定複利 -> T+5 約 +0.501%，勝率 100%
        self.assertAlmostEqual(by["exdiv"]["post5"]["mean"], 1.001 ** 5 - 1, places=4)
        self.assertEqual(by["exdiv"]["post5"]["win"], 1.0)
        self.assertIsNone(engine.event_study(px[:20]))

    @unittest.skipUnless(HIST, "需要回測資料")
    def test_live_formula_equals_backtest(self):
        panel = json.loads((HIST / "panel.json").read_text()); cache = {}; checked = 0
        for r in panel[::97]:
            px = cache.setdefault(r["s"], json.loads((HIST / f"px_{r['s']}.json").read_text()))
            i = next(k for k, p in enumerate(px) if p[0] >= r["ym"] + "-11")
            f = engine.price_features(px[max(0, i - 260):i + 1])
            for k in ("mom5", "hi120", "rsi", "volat"): self.assertAlmostEqual(f[k], r[k], places=9)
            checked += 1
        self.assertGreater(checked, 80)


unittest.main()
