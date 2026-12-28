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

    def test_structure(self):
        x = dict(rev=100, cost=.6, opex=.2, op=.2, other=.0, tax=.04, net=.16, turn=.8, lev=1.5); g = lambda a, b=None: engine.structure_section(dict(struct=[a, b]))
        self.assertEqual(g(x)["tone"], "good"); self.assertEqual(g(dict(x, op=-.1, other=.3))["tone"], "bad"); self.assertEqual(g(dict(x, op=.1, other=.1))["title"], "獲利有不少來自業外")
        self.assertIn("變薄", g(dict(x, op=.1), x)["title"]); self.assertIn("借錢", g(dict(x, lev=4))["kind"]); self.assertIsNone(g(None))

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
