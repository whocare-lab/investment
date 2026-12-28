"""檢驗日期效應：台指期結算日（每月第三個星期三，遇假日順延）、月初月底、季底投信做帳。
用法：calendar_effects.py <回測資料夾> <輸出 json>
大盤用加權指數 2006 年起，切成前後兩段；兩段方向一致且整體 |t|>2 才算站得住腳。"""
import datetime as dt, json, sys, time
from pathlib import Path
import numpy as np, requests
sys.stdout.reconfigure(encoding="utf-8")
D, OUT = Path(sys.argv[1]), Path(sys.argv[2])
f = D / "twii.json"
if not f.exists():
    q = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/%5ETWII", params=dict(period1=1133395200, period2=int(time.time()), interval="1d"),
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=40).json()["chart"]["result"][0]
    f.write_text(json.dumps([[time.strftime("%Y-%m-%d", time.gmtime(t + 28800)), c] for t, c in zip(q["timestamp"], q["indicators"]["quote"][0]["close"]) if c]))
px = dict(json.loads(f.read_text())); days = sorted(px); c = np.array([px[d] for d in days]); r = np.r_[np.nan, c[1:] / c[:-1] - 1]
print("指數", days[0], days[-1], len(days), "最大單日", np.nanmax(np.abs(r)).round(3))


def settle_idx(ds):
    out = []
    for ym in sorted({d[:7] for d in ds}):
        first = dt.date.fromisoformat(ym + "-01"); w = first + dt.timedelta(days=(2 - first.weekday()) % 7 + 14)
        i = int(np.searchsorted(ds, w.isoformat()))
        if i < len(ds) and (dt.date.fromisoformat(ds[i]) - w).days < 15: out.append(i)
    return out


def month_ends(ds): return [i for i in range(len(ds) - 1) if ds[i][:7] != ds[i + 1][:7]]


S, M = settle_idx(days), month_ends(days); Q = [i for i in M if days[i][5:7] in ("03", "06", "09", "12")]
span = lambda ev, a, b: [(i, c[i + b] / c[i + a - 1] - 1) for i in ev if i + a - 1 >= 0 and i + b < len(c)]
WINDOWS = [("結算前 5 日（含結算日）", S, -4, 0), ("結算前 3 日（不含結算日）", S, -3, -1), ("結算日當天", S, 0, 0), ("結算後 3 日", S, 1, 3), ("結算後 5 日", S, 1, 5),
           ("月底最後 3 日", M, -2, 0), ("月底最後 5 日", M, -4, 0), ("月初前 3 日", M, 1, 3), ("月初前 5 日", M, 1, 5), ("跨月：月底最後 1 日到月初第 3 日", M, 0, 3),
           ("季底最後 5 日", Q, -4, 0), ("下季前 5 日", Q, 1, 5), ("年底最後 5 日", [i for i in Q if days[i][5:7] == "12"], -4, 0)]
res = []
for nm, ev, a, b in WINDOWS:
    z = span(ev, a, b); v = np.array([x for _, x in z]); n = b - a + 1
    base = np.array([c[i + n] / c[i] - 1 for i in range(len(c) - n)]); ex = v - base.mean(); half = [i < len(days) // 2 for i, _ in z]
    e1, e2 = ex[half].mean(), ex[~np.array(half)].mean(); t = ex.mean() / (v.std(ddof=1) / len(v) ** .5)
    row = dict(name=nm, n=len(v), days=n, mean=v.mean(), base=base.mean(), win=float(np.mean(v > 0)), base_win=float(np.mean(base > 0)), excess=ex.mean(), t=t, early=e1, late=e2, solid=bool(e1 * e2 > 0 and abs(t) > 2))
    res.append({k: float(x) if isinstance(x, np.floating) else x for k, x in row.items()})
    print(f"{nm:22s} n={len(v):3d} 平均 {v.mean():+.2%} (平常 {base.mean():+.2%}) 上漲 {row['win']:.0%}/{row['base_win']:.0%} t={t:+.1f} 前半 {e1:+.2%} 後半 {e2:+.2%} {'★' if row['solid'] else ''}")
ab = np.abs(r); sv = np.array([ab[i] for i in S]); other = np.nanmean(ab); vol = dict(settle=float(sv.mean()), normal=float(other), t=float((sv.mean() - other) / (sv.std(ddof=1) / len(sv) ** .5)))
print("結算日平均波動", vol)

# 個股：投信做帳。季底前 5 日之前的 40 日投信買超占成交量，前 1/5 vs 其餘
out = {"q_end": [], "q_next": [], "m_end": [], "m_next": []}
stk = {}
for p in D.glob("inst_*.json"):
    s = p.stem[5:]; x = json.loads((D / f"px_{s}.json").read_text()); inst = json.loads(p.read_text())
    stk[s] = ({q[0]: i for i, q in enumerate(x)}, np.array([q[2] for q in x]), np.array([q[3] or 0 for q in x], float), np.array([inst.get(q[0], [0, 0])[1] for q in x], float))
for i in M:
    d0, d1 = days[i], days[i - 5]
    if d1 < "2022-01" or i + 5 >= len(days): continue
    row = []
    for ix, a, v, t in stk.values():
        if any(d not in ix for d in (d0, d1, days[i + 5])): continue
        k = ix[d1]
        if k < 40: continue
        row.append((t[k-39:k+1].sum() / (v[k-39:k+1].sum() or 1), a[ix[d0]] / a[k] - 1, a[ix[days[i+5]]] / a[ix[d0]] - 1))
    if len(row) < 50: continue
    z = np.array(sorted(row, reverse=True)); n = len(z) // 5; g = "q" if i in Q else "m"
    out[g + "_end"].append(z[:n, 1].mean() - z[n:, 1].mean()); out[g + "_next"].append(z[:n, 2].mean() - z[n:, 2].mean())
trust = {}
for k, v in out.items():
    v = np.array(v); trust[k] = dict(n=len(v), mean=float(v.mean()), t=float(v.mean() / (v.std(ddof=1) / len(v) ** .5)), pos=float(np.mean(v > 0))); print("投信買超股相對其他股", k, trust[k])
OUT.write_text(json.dumps(dict(first=days[0], last=days[-1], windows=res, vol=vol, trust=trust), ensure_ascii=False, indent=1), "utf-8")
