"""抓取層：每個網域限流；HTTP 與瀏覽器兩種模式；失敗一律以 SourceError 表示（和「真的沒有活動」區分開來）。"""
from __future__ import annotations

import asyncio
import copy
import logging
from typing import Any, Awaitable, Callable
from urllib.parse import urlsplit

import httpx

from core.antibot import looks_blocked
from core.browser import BrowserError
from core.http_client import fetch

from ..config import Settings

log = logging.getLogger(__name__)


class SourceError(Exception):
    """來源網站抓取失敗，或頁面結構與預期不符（疑似改版）。"""


class Fetcher:
    """共用 httpx client（與可選的瀏覽器）；同一網域一次只送一個請求，且請求之間保留間隔。

    mode="http"    ：一般 HTTP 請求（快、省資源）
    mode="browser" ：Playwright 瀏覽器（會執行 JavaScript，可通過 JS 驗證頁）
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        settings: Settings,
        browser: Any = None,
        mode: str = "http",
        wait_selector: str | None = None,
        scroll: bool = False,
    ):
        self._client = client
        self._s = settings
        self._browser = browser
        self.mode = mode
        self.wait_selector = wait_selector
        self.scroll = scroll
        self._host_locks: dict[str, asyncio.Lock] = {}

    def with_mode(self, mode: str, *, wait_selector: str | None = None, scroll: bool = False) -> "Fetcher":
        """回傳換了模式的副本；與原物件共用 client、瀏覽器與網域鎖。"""
        clone = copy.copy(self)
        clone.mode, clone.wait_selector, clone.scroll = mode, wait_selector, scroll
        return clone

    def _lock(self, url: str) -> asyncio.Lock:
        host = (urlsplit(url).hostname or "").lower()
        return self._host_locks.setdefault(host, asyncio.Lock())

    async def _polite(self, url: str, call: Callable[[], Awaitable[str]]) -> str:
        async with self._lock(url):
            try:
                return await call()
            finally:
                if self._s.request_delay > 0:
                    await asyncio.sleep(self._s.request_delay)

    # ---------- HTTP ----------
    async def _http(self, url: str, method: str, data: dict[str, str] | None) -> str:
        async def call() -> str:
            result = await fetch(
                self._client, url,
                read_body=True,
                max_body_bytes=self._s.max_page_bytes,
                max_retries=self._s.max_retries,
                backoff=self._s.retry_backoff,
                overall_timeout=self._s.timeout * 3,
                method=method,
                data=data,
            )
            if result.failed:
                raise SourceError(f"{method} {url} 失敗：{result.error}")
            if result.status_code is None or result.status_code >= 400:
                raise SourceError(f"{method} {url} 回應 HTTP {result.status_code}")
            if not result.body.strip():
                raise SourceError(f"{method} {url} 回應內容為空（或不是文字頁面）")
            if looks_blocked(result.body):
                raise SourceError(f"{method} {url} 拿到防爬蟲驗證頁，不是真正的內容")
            return result.body

        return await self._polite(url, call)

    # ---------- 瀏覽器 ----------
    async def _via_browser(self, url: str, call: Callable[[Any], Awaitable[str]]) -> str:
        if self._browser is None:
            raise SourceError("瀏覽器模式已停用（SCRAPER_BROWSER=false）")

        async def run() -> str:
            try:
                return await call(self._browser)
            except BrowserError as exc:
                raise SourceError(f"瀏覽器：{exc}") from exc

        return await self._polite(url, run)

    # ---------- 公開介面（各來源 parser 只會用到這兩個）----------
    async def get_html(self, url: str) -> str:
        if self.mode == "browser":
            return await self._via_browser(
                url, lambda b: b.get_html(url, wait_selector=self.wait_selector, scroll=self.scroll))
        return await self._http(url, "GET", None)

    async def post_form(self, url: str, data: dict[str, str]) -> str:
        if self.mode == "browser":
            return await self._via_browser(url, lambda b: b.post_form(url, data))
        return await self._http(url, "POST", data)
