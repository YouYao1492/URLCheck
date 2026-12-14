"""抓取層：每個網域限流；HTTP 與瀏覽器兩種模式；失敗一律以 SourceError 表示（和「真的沒有活動」區分開來）。"""
from __future__ import annotations

import asyncio
import copy
import logging
import re
from pathlib import Path
from datetime import date, datetime, timedelta
from typing import Any, Awaitable, Callable, TypeVar
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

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
        today: date | None = None,
    ):
        self._client = client
        self._s = settings
        self._browser = browser
        # 各來源用來決定「要翻幾頁、要不要抓詳情頁」：結束日早於 cutoff 的活動不會被寫入，就不必抓
        self.today = today or datetime.now(ZoneInfo(settings.timezone)).date()
        self.cutoff = self.today - timedelta(days=settings.keep_past_days)
        self.mode = mode
        self.wait_selector = wait_selector
        self.scroll = scroll
        self._host_locks: dict[str, asyncio.Lock] = {}
        self.label = ""                       # 來源代號，用於快照檔名
        self._snap_counter = [0]              # 以 list 共用，with_mode 的副本也會一起遞增

    def with_mode(self, mode: str, *, wait_selector: str | None = None, scroll: bool = False) -> "Fetcher":
        """回傳換了模式的副本；與原物件共用 client、瀏覽器與網域鎖。"""
        clone = copy.copy(self)
        clone.mode, clone.wait_selector, clone.scroll = mode, wait_selector, scroll
        return clone

    def _snapshot(self, method: str, url: str, status: object, body: str | None) -> None:
        """除錯用：把抓到的頁面存成檔案（含被擋、錯誤的回應），並在 index.tsv 記錄對應網址與狀態。"""
        folder = self._s.snapshot_dir
        if not folder or body is None:
            return
        try:
            root = Path(folder)
            root.mkdir(parents=True, exist_ok=True)
            self._snap_counter[0] += 1
            label = re.sub(r"[^A-Za-z0-9_-]+", "_", self.label or "site")
            name = f"{label}-{self._snap_counter[0]:03d}.html"
            (root / name).write_text(body[:2_000_000], encoding="utf-8", errors="replace")
            with (root / "index.tsv").open("a", encoding="utf-8") as fh:
                fh.write(f"{name}\t{self.mode}\t{method}\t{status}\t{url}\n")
        except OSError as exc:                # 快照失敗不應影響抓取
            log.warning("無法保存快照：%s", exc)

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
            self._snapshot(method, url, result.status_code, result.body)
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
                html = await call(self._browser)
            except BrowserError as exc:
                raise SourceError(f"瀏覽器：{exc}") from exc
            self._snapshot("BROWSER", url, "ok", html)
            return html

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


# ---------------- 各來源共用的輔助函式 ----------------
T = TypeVar("T")
D = TypeVar("D")


async def fetch_details(
    fetcher: Fetcher,
    items: list[T],
    url_of: Callable[[T], str],
    parse: Callable[[str, str], D],
) -> list[tuple[T, D | None]]:
    """逐筆抓詳情頁。單筆失敗只記警告並回傳 None（呼叫端保留列表上的資訊）；全部失敗則視為來源失敗。"""
    results: list[tuple[T, D | None]] = []
    failures = 0
    for item in items:
        url = url_of(item)
        try:
            results.append((item, parse(await fetcher.get_html(url), url)))
        except SourceError as exc:
            failures += 1
            log.warning("詳情頁讀取失敗，保留列表資訊：%s — %s", url, exc)
            results.append((item, None))
    if items and failures == len(items):
        raise SourceError(f"所有詳情頁（{len(items)} 筆）都讀取失敗（網站可能改版或被擋）")
    return results


async def fetch_pages(
    fetcher: Fetcher,
    page_url: Callable[[int], str],
    parse_page: Callable[[str, str], list[T]],
    *,
    max_pages: int,
    keep_going: Callable[[list[T]], bool],
) -> list[T]:
    """依序抓列表頁：第 1 頁失敗會拋出 SourceError；之後的頁面失敗只停止翻頁。

    keep_going(本頁項目) 為 True 才會繼續抓下一頁；空白頁也會停止。
    """
    items: list[T] = []
    for n in range(1, max_pages + 1):
        url = page_url(n)
        try:
            page_items = parse_page(await fetcher.get_html(url), url)
        except SourceError:
            if n == 1:
                raise
            log.warning("第 %d 頁讀取失敗，停止翻頁：%s", n, url)
            break
        if not page_items:
            break
        items.extend(page_items)
        if not keep_going(page_items):
            break
    return items
