"""網站版資料層：在瀏覽器（Pyodide）裡取代 app/data.py。資料由網頁先抓好放進 STORE，engine.py 不必修改。"""
import json

STORE = dict(prices={}, fm={})
HOUR = 3600


class DataError(Exception):
    """可以直接顯示給使用者看的錯誤。"""


def market(): return STORE["market"]
def revenue_yoy(): return {k: dict(v) for k, v in STORE["rev"].items()}
def cashflows(year, season): return STORE["cf"].get(f"{year}_{season}", {})
def restricted(): return STORE["restricted"]


def prices(code, mk):
    p = STORE["prices"].get(code)
    if not p: raise DataError("查不到股價資料。")
    return [list(x) for x in zip(p["d"], p["c"], p["a"], p["v"])]


def finmind(ds, code, start, ttl=None):
    rows = STORE["fm"].get((ds, code))
    if rows is None: raise DataError("財報資料暫時抓不到，請稍後再試。")
    return rows
