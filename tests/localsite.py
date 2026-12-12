"""測試用的本機網站：模擬 JS 渲染、JS 驗證頁、被擋、需捲動才載入內容等情況。"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TABLE = ("<table><tr><th>活動日期</th><th>活動名稱</th><th>地點</th></tr>"
         "<tr><td>2026/09/10</td><td>JS 渲染研討會</td><td>台北</td></tr></table>")

PAGES = {
    # 一般 HTTP 請求只會拿到空殼；表格要等 JavaScript 執行後才出現
    "/js": (200, f"<html><head><title>list</title></head><body><div id='app'></div>"
                 f"<script>setTimeout(function(){{document.getElementById('app').innerHTML="
                 f"{TABLE!r};}}, 300);</script></body></html>"),
    # 驗證頁：1.5 秒後自己導向真正的頁面（模擬 JS challenge 通過）
    "/challenge": (503, "<html><head><title>Just a moment...</title></head><body>Checking your browser"
                        "<script>setTimeout(function(){location.replace('/real');}, 1500);</script></body></html>"),
    "/real": (200, f"<html><head><title>real</title></head><body>{TABLE}</body></html>"),
    # 永遠停在驗證頁
    "/blocked": (403, "<html><head><title>Just a moment...</title></head><body>Checking your browser</body></html>"),
    # 一般的 403
    "/forbidden": (403, "<html><head><title>Forbidden</title></head><body>no</body></html>"),
    # 捲動之後才載入內容
    "/lazy": (200, "<html><head><title>lazy</title></head><body style='height:3000px'><div id='x'>初始</div>"
                   "<script>window.addEventListener('scroll',function(){document.getElementById('x').innerText='捲動'+'後內容';});"
                   "</script></body></html>"),
    "/static": (200, f"<html><head><title>static</title></head><body>{TABLE}</body></html>"),
}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, status, body):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        status, body = PAGES.get(path, (404, "<html><body>nope</body></html>"))
        self._send(status, body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self._send(200, f"<html><body>echo:{self.rfile.read(length).decode()}</body></html>")


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"
