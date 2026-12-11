"""用本機真實 HTTP 伺服器驗證 httpx 串流、內容上限與逾時（不依賴外部網路）。"""
import asyncio
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core.http_client import build_client, fetch


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/ok":
            body = "<html>正常頁面</html>".encode()
            self.send_response(200)
        elif self.path == "/big":
            body = ("x" * 400_000 + "找不到頁面").encode()
            self.send_response(200)
        elif self.path == "/slow":
            time.sleep(3)
            body = b"late"
            self.send_response(200)
        else:
            body = b"nope"
            self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture(scope="module")
def base_url():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


async def _fetch(url, **kw):
    async with build_client(timeout=1.0) as client:
        return await fetch(client, url, **kw)


def test_ok_and_404(base_url):
    ok = asyncio.run(_fetch(base_url + "/ok", read_body=True))
    assert ok.status_code == 200 and "正常頁面" in ok.body
    gone = asyncio.run(_fetch(base_url + "/nothing"))
    assert gone.status_code == 404 and gone.body == ""     # 未要求內容就不讀


def test_body_is_capped(base_url):
    res = asyncio.run(_fetch(base_url + "/big", read_body=True, max_body_bytes=1024))
    assert res.status_code == 200 and len(res.body) <= 1024 and "找不到頁面" not in res.body


def test_timeout_is_classified(base_url):
    res = asyncio.run(_fetch(base_url + "/slow", max_retries=0))
    assert res.error_kind == "timeout"


def test_connection_refused_is_connect(base_url):
    res = asyncio.run(_fetch("http://127.0.0.1:9/", max_retries=0))
    assert res.error_kind == "connect"
