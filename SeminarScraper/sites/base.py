"""抓取層：每個網域限流 + 失敗一律以 SourceError 表示（和「真的沒有活動」區分開來）。"""
from __future__ import annotations

import asyncio
import logging
from urllib.parse import urlsplit

import httpx

from core.http_client import fetch

from ..config import Settings

log = logging.getLogger(__name__)


class SourceError(Exception):
    """來源網站抓取失敗，或頁面結構與預期不符（疑似改版）。"""


class Fetcher:
    """共用 httpx client；同一網域一次只送一個請求，且請求之間保留間隔，避免被封鎖。"""

    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self._client = client
        self._s = settings
        self._host_locks: dict[str, asyncio.Lock] = {}

    def _lock(self, url: str) -> asyncio.Lock:
        host = (urlsplit(url).hostname or "").lower()
        return self._host_locks.setdefault(host, asyncio.Lock())

    async def _request(self, url: str, method: str, data: dict[str, str] | None) -> str:
        async with self._lock(url):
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
            if self._s.request_delay > 0:
                await asyncio.sleep(self._s.request_delay)
        if result.failed:
            raise SourceError(f"{method} {url} 失敗：{result.error}")
        if result.status_code is None or result.status_code >= 400:
            raise SourceError(f"{method} {url} 回應 HTTP {result.status_code}")
        if not result.body.strip():
            raise SourceError(f"{method} {url} 回應內容為空（或不是文字頁面）")
        return result.body

    async def get_html(self, url: str) -> str:
        return await self._request(url, "GET", None)

    async def post_form(self, url: str, data: dict[str, str]) -> str:
        return await self._request(url, "POST", data)
