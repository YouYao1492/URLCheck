"""測試輔助：用本機 fixture 取代網路的抓取器（介面與 SeminarScraper.sites.base.Fetcher 相同）。"""
from datetime import date, timedelta
from pathlib import Path

from SeminarScraper.sites.base import SourceError

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(site: str, name: str) -> str:
    return (FIXTURES / site / f"{name}.html").read_text(encoding="utf-8")


class StaticFetcher:
    def __init__(self, pages=None, posts=None, today=date(2026, 12, 12), keep_past_days=30):
        self.pages = pages or {}          # url -> html
        self.posts = posts or {}          # (url, __EVENTTARGET) -> html
        self.today = today
        self.cutoff = today - timedelta(days=keep_past_days)
        self.requested: list = []
        self.post_data: list = []

    def with_mode(self, *a, **kw):
        return self

    async def get_html(self, url: str) -> str:
        self.requested.append(("GET", url))
        if url not in self.pages:
            raise SourceError(f"GET {url} 回應 HTTP 404")
        return self.pages[url]

    async def post_form(self, url: str, data: dict) -> str:
        key = (url, data.get("__EVENTTARGET"))
        self.post_data.append(data)
        self.requested.append(("POST", *key))
        if key not in self.posts:
            raise SourceError(f"POST {url} 回應 HTTP 500")
        return self.posts[key]


# ---------------- 依網址關鍵字回應頁面（HTTP transport 與假瀏覽器共用）----------------
import httpx  # noqa: E402

HTML_HEADERS = {"content-type": "text/html; charset=utf-8"}


def route(routes: dict, url: str):
    """回傳第一個（最長的）關鍵字出現在 url 中的頁面；找不到回傳 None。"""
    for key in sorted(routes, key=len, reverse=True):
        if key in url:
            return routes[key]
    return None


def routes_transport(routes: dict, status_default: int = 404, counter: list | None = None) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        if counter is not None:
            counter.append(str(req.url))
        body = route(routes, str(req.url))
        if body is None:
            return httpx.Response(status_default)
        return httpx.Response(200, text=body, headers=HTML_HEADERS)
    return httpx.MockTransport(handler)


def constant_transport(status: int, text: str = "", counter: list | None = None) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        if counter is not None:
            counter.append(str(req.url))
        return httpx.Response(status, text=text, headers=HTML_HEADERS)
    return httpx.MockTransport(handler)
