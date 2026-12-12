import asyncio

import httpx
import pytest

from core.http_client import FetchResult
from URLChecker.checker import DEAD, OK, UNCERTAIN, CheckResult, check_urls, classify, is_whitelisted, normalize_url
from URLChecker.config import Settings


@pytest.mark.parametrize("raw,expected", [
    ("https://example.com/a", "https://example.com/a"),
    ("  http://example.com  ", "http://example.com"),
    ("example.com/path", "https://example.com/path"),
    ("www.example.com", "https://www.example.com"),
    ("//cdn.example.com/x", "https://cdn.example.com/x"),
    ("https://例子.台灣/頁面", "https://例子.台灣/頁面"),
    ("", None),
    ("   ", None),
    (None, None),
    ("hello world", None),
    ("not a url", None),
    ("localhostonly", None),
    ("mailto:a@b.com", None),
    ("javascript:void(0)", None),
    ("ftp://example.com/file", None),
    ("https://", None),
    ("https://exa mple.com", None),
])
def test_normalize_url(raw, expected):
    assert normalize_url(raw) == expected


def test_whitelist_domain_boundary():
    wl = ["https://example.com"]
    assert is_whitelisted("https://example.com", wl)
    assert is_whitelisted("https://example.com/news/1", wl)
    assert is_whitelisted("https://EXAMPLE.com/x", wl)
    assert is_whitelisted("https://example.com:8080/x", wl)
    assert not is_whitelisted("https://example.com.evil.net/x", wl)
    assert not is_whitelisted("https://example.community", wl)


def test_whitelist_path_prefix_is_plain_startswith():
    wl = ["https://example.com/news"]
    assert is_whitelisted("https://example.com/news/2026", wl)
    assert is_whitelisted("https://example.com/news-archive", wl)
    assert not is_whitelisted("https://example.com/other", wl)


@pytest.mark.parametrize("fetched,keywords,verdict", [
    (FetchResult(200, "u"), (), OK),
    (FetchResult(301, "u"), (), OK),
    (FetchResult(404, "u"), (), DEAD),
    (FetchResult(410, "u"), (), DEAD),
    (FetchResult(403, "u"), (), UNCERTAIN),
    (FetchResult(429, "u"), (), UNCERTAIN),
    (FetchResult(500, "u"), (), UNCERTAIN),
    (FetchResult(503, "u"), (), UNCERTAIN),
    (FetchResult(200, "u", body="很抱歉，找不到頁面"), ("找不到頁面",), DEAD),
    (FetchResult(200, "u", body="正常內容"), ("找不到頁面",), OK),
    (FetchResult(error="x", error_kind="connect"), (), DEAD),
    (FetchResult(error="x", error_kind="timeout"), (), UNCERTAIN),
    (FetchResult(error="x", error_kind="ssl"), (), UNCERTAIN),
    (FetchResult(error="x", error_kind="redirect"), (), UNCERTAIN),
])
def test_classify(fetched, keywords, verdict):
    assert classify(fetched, keywords).verdict == verdict


def _settings(**kw):
    base = dict(max_retries=2, retry_backoff=0.0, timeout=5.0, keywords=("找不到頁面",))
    base.update(kw)
    return Settings(**base)


def test_check_urls_with_mock_transport():
    calls = {"flaky": 0, "boom": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/ok":
            return httpx.Response(200, text="hello", headers={"content-type": "text/html"})
        if path == "/gone":
            return httpx.Response(404)
        if path == "/forbidden":
            return httpx.Response(403)
        if path == "/soft":
            return httpx.Response(200, text="<h1>找不到頁面</h1>", headers={"content-type": "text/html; charset=utf-8"})
        if path == "/pdf":
            return httpx.Response(200, content="%PDF-1.4 找不到頁面".encode(), headers={"content-type": "application/pdf"})
        if path == "/flaky":
            calls["flaky"] += 1
            return httpx.Response(503 if calls["flaky"] == 1 else 200)
        if path == "/boom":
            calls["boom"] += 1
            return httpx.Response(503)
        if path == "/redirect":
            return httpx.Response(302, headers={"location": "https://a.test/ok"})
        if path == "/dns":
            raise httpx.ConnectError("name resolution failed")
        return httpx.Response(200)

    urls = [f"https://a.test/{p}" for p in
            ["ok", "gone", "forbidden", "soft", "pdf", "flaky", "boom", "redirect", "dns", "ok"]]
    results = asyncio.run(check_urls(urls, _settings(), transport=httpx.MockTransport(handler)))

    v = lambda p: results[f"https://a.test/{p}"].verdict
    assert v("ok") == OK
    assert v("gone") == DEAD
    assert v("forbidden") == UNCERTAIN
    assert v("soft") == DEAD
    assert v("pdf") == OK              # 非文字內容不做關鍵字比對
    assert v("flaky") == OK and calls["flaky"] == 2     # 重試後恢復
    assert v("boom") == UNCERTAIN and calls["boom"] == 3  # 重試 2 次後放棄
    assert v("redirect") == OK
    assert v("dns") == DEAD
    assert len(results) == 9            # 重複網址只請求一次


def test_check_urls_empty():
    assert asyncio.run(check_urls([], _settings())) == {}


# ---- 格式錯誤原因 / 空白處理 ----
from URLChecker.checker import normalize_url_ex  # noqa: E402


def test_spaces_in_http_url_are_encoded_like_the_old_version():
    assert normalize_url_ex("https://example.com/a b?q=x y") == ("https://example.com/a%20b?q=x%20y", "")


@pytest.mark.parametrize("raw,reason_part", [
    ("https://a.com https://b.com", "多個網址"),
    ("http://a.com/x\nhttps://b.com/y", "多個網址"),
    ("see example.com now", "含空白"),
    ("mailto:a@b.com", "不是網頁連結"),
    ("N/A", "不像網址"),
    ("https://", "缺少網域"),
    ("https://exa mple.com", "網域含空白"),
    ("ftp://x.com/f", "不支援"),
    ("", "空白"),
])
def test_invalid_reasons(raw, reason_part):
    url, reason = normalize_url_ex(raw)
    assert url is None and reason_part in reason
