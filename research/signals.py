"""逐一檢驗訊號：每月 11 日（上月營收已公布）收盤後算訊號，次一交易日收盤買進，持有 21 個交易日。
IC = 訊號排名與下月報酬排名的相關係數。前段期間用來挑訊號，後段只用來驗收。"""
import json, sys
from pathlib import Path
import numpy as np
sys.stdout.reconfigure(encoding="utf-8")
D = Path(sys.argv[1]); SPLIT = "2025-01"; HOLD = 21
rank = lambda x: np.argsort(np.argsort(x)).astype(float)


def load():
    univ = [s for s, _ in json.loads((D / "universe.json").read_text())]
    rev = {}
    for f in D.glob("rev_*.json"):
        _, mk, y, m = f.stem.split("_")
        for s, v in json.loads(f.read_text()).items(): rev[(s, int(y) * 12 + int(m) - 1)] = v
    out, ends = [], []
    for s in univ:
        px = json.loads((D / f"px_{s}.json").read_text())
        if len(px) < 300: continue
        dates = [p[0] for p in px]; ends.append(dates[-1])
        c = np.array([p[1] for p in px]); a = np.array([p[2] for p in px]); v = np.array([p[3] or 0 for p in px], float)
        f = D / f"inst_{s}.json"; inst = json.loads(f.read_text()) if f.exists() else None
        ia = np.array([inst.get(d, [0, 0]) for d in dates], float) if inst else None
        jump = np.r_[False, np.abs(a[1:] / a[:-1] - 1) > .25]  # 漲跌幅限制是 10%，超過 25% 是減資、分割未還原或新上市
        for ym in range(2022 * 12, 2026 * 12 + 11):
            key = f"{ym//12}-{ym%12+1:02d}"
            i = next((k for k in range(np.searchsorted(dates, key + "-11"), len(dates))), None)
            if i is None or not dates[i].startswith(key) or i < 125 or i + 1 + HOLD >= len(a): continue
            if np.mean(c[i-19:i+1] * v[i-19:i+1]) < 2e7 or jump[i-119:i+2+HOLD].any(): continue
            yo = []
            for k in range(1, 7):
                r = rev.get((s, ym - k)); yo.append(r[0] / r[1] - 1 if r and r[0] and r[1] and r[1] > 0 else np.nan)
            r12 = [rev.get((s, ym - k), [None])[0] for k in range(1, 13)]
            dl = np.diff(a[i-14:i+1]); up, dn = dl[dl > 0].sum(), -dl[dl < 0].sum()
            ma20, ma60 = a[i-19:i+1].mean(), a[i-59:i+1].mean()
            vol20 = v[i-19:i+1].sum() or 1
            out.append(dict(s=s, ym=key, fwd=a[i+1+HOLD] / a[i+1] - 1,
                rev_yoy=yo[0], rev_yoy3=np.mean(yo[:3]), rev_acc=np.mean(yo[:3]) - np.mean(yo[3:6]),
                rev_high=float(None not in r12 and r12[0] >= max(r12)),
                mom5=a[i]/a[i-5]-1, mom20=a[i]/a[i-20]-1, mom60=a[i]/a[i-60]-1, mom120=a[i]/a[i-120]-1,
                ma20=a[i]/ma20-1, ma60=a[i]/ma60-1, trend=float(a[i] > ma20 > ma60),
                rsi=100*up/(up+dn) if up+dn else 50, hi120=a[i]/a[i-119:i+1].max()-1,
                volat=-np.std(np.diff(np.log(a[i-60:i+1]))), volup=v[i-4:i+1].mean()/(v[i-59:i+1].mean() or 1),
                foreign=ia[i-19:i+1, 0].sum()/vol20 if inst else np.nan, trust=ia[i-19:i+1, 1].sum()/vol20 if inst else np.nan))
    print("樣本", len(out), "檔數", len({o['s'] for o in out}), "提早結束交易的檔數", sum(e < "2026-12" for e in ends))
    return out


def ics(rows, k):
    r = {}
    for ym in sorted({o["ym"] for o in rows}):
        x = [(o[k], o["fwd"]) for o in rows if o["ym"] == ym and np.isfinite(o[k])]
        if len(x) >= 25 and len({p[0] for p in x}) > 1:
            z = np.array(x); r[ym] = np.corrcoef(z[:, 0] if len(set(z[:, 0])) == 2 else rank(z[:, 0]), rank(z[:, 1]))[0, 1]
    return r


if __name__ == "__main__":
    rows = load(); (D / "panel.json").write_text(json.dumps(rows))
    f = np.array([o["fwd"] for o in rows]); print(f"全體：上漲機率 {np.mean(f>0):.1%} 平均 {f.mean():.2%} 中位數 {np.median(f):.2%}")
    print(f"{'訊號':10s} 前段IC   t值 | 後段IC   t值")
    for k in [k for k in rows[0] if k not in ("s", "ym", "fwd")]:
        z = ics(rows, k); A = np.array([v for m, v in z.items() if m < SPLIT]); B = np.array([v for m, v in z.items() if m >= SPLIT])
        t = lambda q: q.mean() / q.std(ddof=1) * len(q) ** .5
        print(f"{k:10s} {A.mean():+.3f} {t(A):+5.1f} | {B.mean():+.3f} {t(B):+5.1f}  (月數 {len(A)}/{len(B)})")
