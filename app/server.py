"""本機網頁伺服器。直接執行會開啟獨立視窗；設定環境變數 PORT 則以網站模式執行。"""
import json, os, shutil, socket, subprocess, sys, threading, time, traceback, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import data, engine

HERE = Path(__file__).resolve().parent
last_ping = [time.time()]


def route(path, q):
    if path == "/api/ping": return {"ok": True}
    if path == "/api/calendar": return engine.calendar()
    if path == "/api/method": return engine.method()
    if path == "/api/analyze":
        row, hits = engine.resolve(q.get("q", ""))
        return engine.analyze(row["code"]) if row else {"choices": hits, "q": q.get("q", "")}
    if path == "/api/compare":
        names = [x for x in q.get("q", "").split(",") if x.strip()][:3]; codes = []
        for n in names:
            row, hits = engine.resolve(n)
            if not row: return {"choices": hits, "q": n}
            if row["code"] not in codes: codes.append(row["code"])
        if len(codes) < 2: raise data.DataError("請至少輸入兩檔不同的股票。")
        return engine.compare(codes)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def send(self, status, body, ctype):
        self.send_response(status); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store"); self.send_header("X-Content-Type-Options", "nosniff"); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        last_ping[0] = time.time(); u = urlparse(self.path)
        try:
            if u.path in ("/", "/index.html"): return self.send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
            status = 200
            try:
                r = route(u.path, {k: v[0][:60] for k, v in parse_qs(u.query).items()})
                if r is None: status, r = 404, {"error": "找不到這個頁面。"}
            except data.DataError as e: status, r = 503, {"error": str(e)}
            except Exception:
                traceback.print_exc(); status, r = 500, {"error": "分析時發生問題，請稍後再試一次。"}
            self.send(status, json.dumps(engine.clean(r), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError): pass


def open_window(url):
    bases = [os.environ.get(k, "") for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    for p in [os.path.join(b, x) for x in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe") for b in bases if b] + [shutil.which("chrome")]:
        if p and Path(p).exists(): subprocess.Popen([p, f"--app={url}", "--window-size=1280,900"]); return
    webbrowser.open(url)


def main():
    if sys.stdout is None: sys.stdout = sys.stderr = open(os.devnull, "w")
    if os.environ.get("PORT"):
        ThreadingHTTPServer((os.environ.get("HOST", "127.0.0.1"), int(os.environ["PORT"])), Handler).serve_forever(); return
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler); threading.Thread(target=srv.serve_forever, daemon=True).start()
    if "--no-window" in sys.argv: print(port, flush=True)
    else: open_window(f"http://127.0.0.1:{port}/")
    while time.time() - last_ping[0] < 300: time.sleep(5)  # 視窗關閉、五分鐘沒有心跳就自動結束


if __name__ == "__main__": main()
