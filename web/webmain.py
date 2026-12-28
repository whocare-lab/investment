"""網頁與 engine.py 之間的橋樑。瀏覽器裡不能開執行緒，所以改成依序執行。"""
import concurrent.futures as cf
import json


class _Done:
    def __init__(self, v): self.v = v
    def result(self): return self.v


class _Sync:
    def __init__(self, *a): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def map(self, f, *it): return [f(*x) for x in zip(*it)]
    def submit(self, f, *a): return _Done(f(*a))


cf.ThreadPoolExecutor = _Sync
import data
import engine

def _quick(x, rev):
    q = data.STORE["quick"].get(x["code"])
    return dict(q, rev_yoy=x.get("rev_yoy")) if q else None


engine.quick = _quick


def boot(text): data.STORE.update(json.loads(text))
def put_prices(code, text): data.STORE["prices"][code] = json.loads(text)
def put_fm(ds, code, text): data.STORE["fm"][(ds, code)] = json.loads(text)["data"]


def call(fn, *a):
    try: r = fn(*a)
    except data.DataError as e: r = {"error": str(e)}
    return json.dumps(engine.clean(r), ensure_ascii=False)


def _resolve(q):
    row, hits = engine.resolve(q)
    return {"code": row["code"]} if row else {"choices": hits, "q": q}


def resolve(q): return call(_resolve, q)
def analyze(code): return call(engine.analyze, code)
def compare(codes): return call(engine.compare, codes.split(","))
def method(): return call(engine.method)
def calendar(): return call(engine.calendar)
