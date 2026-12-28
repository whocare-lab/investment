"""把前段期間（2022–2024）有效的訊號合成 0–100 分，用後段（2025–2026）驗收，輸出 app 用的對照表。
三組等權重：營收動能、股價強度、穩定度。百分位刻度只取自前段資料。"""
import json, sys
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding="utf-8")
D, OUT = Path(sys.argv[1]), Path(sys.argv[2]); SPLIT = "2025-01"; COST = 0.00585
GROUPS = {"revenue": ["rev_yoy", "rev_acc"], "strength": ["mom5", "hi120", "rsi"], "stability": ["volat"]}
BINS = [(0, 35), (35, 45), (45, 55), (55, 65), (65, 101)]

rows = [r for r in json.loads((D / "panel.json").read_text()) if all(np.isfinite(r[k]) for g in GROUPS.values() for k in g)]
early = [s for s, _ in json.loads((D / "universe.json").read_text()) if (p := json.loads((D / f"px_{s}.json").read_text())) and p[-1][0] < "2026-12"]
print("樣本", len(rows), "價格提早結束的公司", len(early))
tr = [r for r in rows if r["ym"] < SPLIT]
grid = {k: np.quantile([r[k] for r in tr], np.linspace(0, 1, 21)) for g in GROUPS.values() for k in g}
pct = lambda k, v: float(np.interp(v, grid[k], np.linspace(0, 100, 21)))
for r in rows: r["score"] = float(np.mean([np.mean([pct(k, r[k]) for k in ks]) for ks in GROUPS.values()]))
mm = {}
for r in rows: mm.setdefault(r["ym"], []).append(r["fwd"])
for r in rows: r["ex"] = r["fwd"] - np.mean(mm[r["ym"]])


def table(rs, name):
    print("\n" + name, "樣本", len(rs)); res = []
    for lo, hi in BINS:
        q = [r for r in rs if lo <= r["score"] < hi]; f = np.array([r["fwd"] for r in q]); e = np.array([r["ex"] for r in q])
        d = dict(lo=lo, hi=min(hi, 100), n=len(q), win=float(np.mean(f > COST)), mean=float(f.mean() - COST), median=float(np.median(f) - COST),
                 excess=float(e.mean()), beat=float(np.mean(e > 0)), bad=float(np.mean(f < -.10)), p10=float(np.quantile(f, .1)), p90=float(np.quantile(f, .9)))
        res.append(d); print(f"{lo:3d}-{hi:3d} n={d['n']:5d} 扣成本後賺錢 {d['win']:.1%} 平均 {d['mean']:+.2%} 中位 {d['median']:+.2%} 相對同月 {d['excess']:+.2%} 跌逾10% {d['bad']:.1%}")
    return res


tables = {"train": table(tr, "前段 2022–2024"), "test": table([r for r in rows if r["ym"] >= SPLIT], "後段驗收 2025–2026"), "all": table(rows, "全部")}
rng = np.random.default_rng(1); spread = {}
for nm, rs in (("train", tr), ("test", [r for r in rows if r["ym"] >= SPLIT])):
    by = {}
    for r in rs: by.setdefault(r["ym"], []).append(r)
    ds = []
    for q in by.values():
        q = sorted(q, key=lambda r: r["score"]); n = len(q) // 5
        ds.append(np.mean([r["fwd"] for r in q[-n:]]) - np.mean([r["fwd"] for r in q[:n]]))
    ds = np.array(ds); b = [rng.choice(ds, len(ds)).mean() for _ in range(5000)]
    spread[nm] = dict(mean=float(ds.mean()), lo=float(np.quantile(b, .025)), hi=float(np.quantile(b, .975)), months=len(ds), pos=float(np.mean(ds > 0)))
    print(nm, "每月最高分1/5 減 最低分1/5", {k: round(v, 4) for k, v in spread[nm].items()})
OUT.write_text(json.dumps(dict(groups=GROUPS, grid={k: [float(x) for x in v] for k, v in grid.items()}, tables=tables, spread=spread,
    n=len(rows), stocks=len({r["s"] for r in rows}), first=min(mm), last=max(mm), cost=COST, base_win=float(np.mean([r["fwd"] > COST for r in rows]))), indent=1))
