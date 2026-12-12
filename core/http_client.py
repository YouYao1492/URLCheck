"""非同步 HTTP 請求層（httpx）：逾時、重試、只讀取需要的內容量。

fetch() 永遠回傳 FetchResult，不會對呼叫端拋出網路例外；
失敗原因以 error_kind 分類，讓上層決定「確定失效」或「暫時性問題」。
"""
from __future__ import annotations

import asyncio
import logging
import ssl
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
}

RETRY_STATUS = frozenset({429, 500, 502, 503, 504})
RETRY_KINDS = frozenset({"timeout", "connect", "network"})

# error_kind: timeout | connect | ssl | redirect | network | other


@dataclass
class FetchResult:
    status_code: int | None = None
    final_url: str = ""
    body: str = ""
    error: str = ""
    error_kind: str = ""

    @property
    def failed(self) -> bool:
        return bool(self.error_kind)


def build_client(
    *,
    timeout: float = 10.0,
    verify: bool = True,
    max_redirects: int = 5,
    headers: dict[str, str] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={**DEFAULT_HEADERS, **(headers or {})},
        timeout=httpx.Timeout(timeout),
        verify=verify,
        follow_redirects=True,
        max_redirects=max_redirects,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
        transport=transport,
    )


def _is_text_like(content_type: str) -> bool:
    ct = content_type.lower()
    return not ct or ct.startswith("text/") or "json" in ct or "xml" in ct


def _is_ssl_error(exc: BaseException) -> bool:
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, ssl.SSLError) or "CERTIFICATE" in str(cur).upper():
            return True
        cur = cur.__cause__ or cur.__context__
    return False


def _from_exception(exc: Exception) -> FetchResult:
    if isinstance(exc, httpx.TimeoutException):
        kind = "timeout"
    elif isinstance(exc, httpx.TooManyRedirects):
        kind = "redirect"
    elif isinstance(exc, httpx.ConnectError):
        kind = "ssl" if _is_ssl_error(exc) else "connect"
    elif isinstance(exc, (httpx.NetworkError, httpx.ProtocolError)):
        kind = "network"
    else:
        kind = "other"
    message = f"{type(exc).__name__}: {exc}".strip()[:200]
    return FetchResult(error=message, error_kind=kind)


async def _fetch_once(
    client: httpx.AsyncClient,
    url: str,
    read_body: bool,
    max_body_bytes: int,
    method: str = "GET",
    data: dict[str, str] | None = None,
) -> FetchResult:
    async with client.stream(method, url, data=data) as resp:
        body = ""
        if read_body and _is_text_like(resp.headers.get("content-type", "")):
            chunks: list[bytes] = []
            size = 0
            async for chunk in resp.aiter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size >= max_body_bytes:
                    break
            raw = b"".join(chunks)[:max_body_bytes]
            body = raw.decode(resp.encoding or "utf-8", errors="replace")
        return FetchResult(status_code=resp.status_code, final_url=str(resp.url), body=body)


async def fetch(
    client: httpx.AsyncClient,
    url: str,
    *,
    read_body: bool = False,
    max_body_bytes: int = 256 * 1024,
    max_retries: int = 2,
    backoff: float = 1.0,
    overall_timeout: float = 30.0,
    method: str = "GET",
    data: dict[str, str] | None = None,
) -> FetchResult:
    """請求一個網址（預設 GET，也可 POST 表單）；暫時性錯誤（逾時、連線錯誤、429/5xx）會以指數退避重試。

    只在 read_body=True 時才下載內容，且最多讀 max_body_bytes，
    避免檢查連結時把大型 PDF / 檔案整個抓下來。
    """
    result = FetchResult(error="未執行", error_kind="other")
    for attempt in range(max_retries + 1):
        try:
            result = await asyncio.wait_for(
                _fetch_once(client, url, read_body, max_body_bytes, method, data),
                timeout=overall_timeout
            )
        except asyncio.TimeoutError:
            result = FetchResult(error="整體請求逾時", error_kind="timeout")
        except Exception as exc:  # noqa: BLE001 - 網路層例外種類繁多，統一轉成 FetchResult
            result = _from_exception(exc)

        retryable = result.error_kind in RETRY_KINDS or result.status_code in RETRY_STATUS
        if not retryable or attempt == max_retries:
            return result
        delay = backoff * (2 ** attempt)
        log.debug("重試 %s（第 %d 次，%.1fs 後）", url, attempt + 1, delay)
        await asyncio.sleep(delay)
    return result
