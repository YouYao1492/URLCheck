"""連結檢查邏輯：網址正規化、白名單、結果分類、並行檢查。"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urlsplit

import httpx

from core.http_client import FetchResult, build_client, fetch

from .config import Settings

log = logging.getLogger(__name__)

OK = "ok"
DEAD = "dead"
UNCERTAIN = "uncertain"

DEAD_STATUS = frozenset({404, 410})

_SCHEME = re.compile(r"^[a-z][a-z0-9+.\-]*://", re.I)
_NON_WEB_SCHEME = re.compile(r"^(mailto|tel|javascript|data|file|ftp|sms):", re.I)
_HOSTLIKE = re.compile(r"^[^\s/:?#]+\.[^\s/:?#]+")


@dataclass(frozen=True)
class CheckResult:
    verdict: str
    reason: str = ""
    status_code: int | None = None


def normalize_url_ex(raw: str | None) -> tuple[str | None, str]:
    """回傳 (可請求的 http(s) 網址, 原因)；無法辨識時網址為 None，原因說明為何不是有效網址。

    - 前後空白會去除
    - 缺少 scheme 但看起來像網域（含 "."）時自動補 https://
    - http(s) 網址路徑中的空白會編碼為 %20（舊版 axios 也是這樣處理）；
      但同一格出現多個網址則視為格式錯誤
    - mailto:、javascript: 等非網頁連結視為格式錯誤
    """
    url = (raw or "").strip()
    if not url:
        return None, "空白"
    has_scheme = bool(_SCHEME.match(url))
    if re.search(r"\s", url):
        if len(re.findall(r"https?://", url, re.I)) > 1:
            return None, "儲存格內含多個網址"
        if not has_scheme:
            return None, "含空白，不像網址"
        url = re.sub(r"\s", "%20", url)

    if has_scheme:
        pass
    elif url.startswith("//"):
        url = "https:" + url
    elif _NON_WEB_SCHEME.match(url):
        return None, "不是網頁連結（mailto / tel / javascript 等）"
    elif _HOSTLIKE.match(url):
        url = "https://" + url
    else:
        return None, "不像網址（缺少 http(s):// 或網域）"

    try:
        parts = urlsplit(url)
    except ValueError:
        return None, "網址格式無法解析"
    if parts.scheme.lower() not in ("http", "https"):
        return None, f"不支援的通訊協定：{parts.scheme}"
    if not parts.hostname:
        return None, "缺少網域"
    if "%" in parts.hostname:
        return None, "網域含空白或非法字元"
    return url, ""


def normalize_url(raw: str | None) -> str | None:
    return normalize_url_ex(raw)[0]


def is_whitelisted(url: str, whitelist: Iterable[str]) -> bool:
    """前綴比對（不分大小寫）。

    若白名單項目只有網域（無路徑），要求邊界符號，
    避免 https://example.com 誤放行 https://example.com.evil.net。
    """
    low = url.lower()
    for prefix in whitelist:
        if not prefix or not low.startswith(prefix):
            continue
        if urlsplit(prefix).path in ("", "/") and not prefix.endswith("/"):
            if len(low) != len(prefix) and low[len(prefix)] not in "/?#:":
                continue
        return True
    return False


def classify(fetched: FetchResult, keywords: tuple[str, ...] = ()) -> CheckResult:
    """把原始請求結果歸類為 成功 / 失效 / 待確認。

    失效：404/410、DNS 或連線失敗、內容含失效關鍵字
    待確認：403/401/429、其他 4xx、5xx、逾時、SSL 憑證問題、轉址過多、其他網路錯誤
    """
    if fetched.failed:
        verdict = DEAD if fetched.error_kind == "connect" else UNCERTAIN
        return CheckResult(verdict, fetched.error)

    code = fetched.status_code
    if code in DEAD_STATUS:
        return CheckResult(DEAD, f"HTTP {code}", code)

    for keyword in keywords:
        if keyword and keyword in fetched.body:
            return CheckResult(DEAD, f"內容含關鍵字「{keyword}」", code)

    if code is not None and code >= 400:
        hint = "（可能被防爬蟲擋住）" if code in (401, 403, 429) else ""
        return CheckResult(UNCERTAIN, f"HTTP {code}{hint}", code)
    return CheckResult(OK, "", code)


async def check_urls(
    urls: Iterable[str],
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, CheckResult]:
    """並行檢查網址（相同網址只請求一次）。

    同時受「全域併發」與「單一網域併發」兩層限制，降低被目標站封鎖的機率。
    """
    unique = list(dict.fromkeys(urls))
    results: dict[str, CheckResult] = {}
    if not unique:
        return results

    global_sem = asyncio.Semaphore(settings.max_concurrency)
    host_sems: dict[str, asyncio.Semaphore] = {}
    total = len(unique)
    done = 0
    read_body = bool(settings.keywords)

    async with build_client(
        timeout=settings.timeout, verify=settings.verify_ssl, transport=transport
    ) as client:

        async def worker(url: str) -> None:
            nonlocal done
            host = (urlsplit(url).hostname or "").lower()
            host_sem = host_sems.setdefault(host, asyncio.Semaphore(settings.per_host_concurrency))
            async with host_sem, global_sem:
                try:
                    fetched = await fetch(
                        client, url,
                        read_body=read_body,
                        max_body_bytes=settings.max_body_bytes,
                        max_retries=settings.max_retries,
                        backoff=settings.retry_backoff,
                        overall_timeout=settings.timeout * 3,
                    )
                    results[url] = classify(fetched, settings.keywords)
                except Exception as exc:  # noqa: BLE001 - 單一網址的錯誤不應中斷整批檢查
                    log.exception("檢查 %s 時發生內部錯誤", url)
                    results[url] = CheckResult(UNCERTAIN, f"內部錯誤: {exc}")
            done += 1
            if done % 50 == 0 or done == total:
                log.info("進度 %d/%d", done, total)

        await asyncio.gather(*(worker(u) for u in unique))
    return results
