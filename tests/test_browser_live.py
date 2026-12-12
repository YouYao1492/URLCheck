"""用真實的 Chromium 驗證 core/browser.py（沒有裝瀏覽器時自動略過）。"""
import asyncio

import pytest

pytest.importorskip("playwright")

from core.browser import BrowserError, BrowserOptions, BrowserPool
from tests.localsite import start_server


@pytest.fixture(scope="module")
def base():
    server, url = start_server()
    yield url
    server.shutdown()


def _run(base_url, scenario, **opts):
    async def go():
        pool = BrowserPool(BrowserOptions(**opts))
        try:
            return await scenario(pool, base_url)
        finally:
            await pool.close()
    try:
        return asyncio.run(go())
    except BrowserError as exc:
        if "無法啟動瀏覽器" in str(exc) or "未安裝" in str(exc):
            pytest.skip(str(exc))
        raise


def test_javascript_rendered_content(base):
    async def scenario(pool, b):
        plain = await pool.get_html(b + "/js")                       # 不等待 → 可能還沒渲染
        waited = await pool.get_html(b + "/js", wait_selector="table")
        return plain, waited
    _, waited = _run(base, scenario)
    assert "JS 渲染研討會" in waited


def test_js_challenge_resolves(base):
    async def scenario(pool, b):
        return await pool.get_html(b + "/challenge")
    html = _run(base, scenario, challenge_wait=10.0, settle_timeout=1.0)
    assert "JS 渲染研討會" in html and "Just a moment" not in html


def test_permanent_challenge_raises(base):
    async def scenario(pool, b):
        await pool.get_html(b + "/blocked")
    with pytest.raises(BrowserError, match="防爬蟲"):
        _run(base, scenario, challenge_wait=2.0, settle_timeout=1.0)


def test_http_error_raises(base):
    async def scenario(pool, b):
        await pool.get_html(b + "/forbidden")
    with pytest.raises(BrowserError, match="HTTP 403"):
        _run(base, scenario)


def test_scroll_triggers_lazy_content(base):
    async def scenario(pool, b):
        return await pool.get_html(b + "/lazy"), await pool.get_html(b + "/lazy", scroll=True)
    without, with_scroll = _run(base, scenario)
    assert "捲動後內容" not in without and "捲動後內容" in with_scroll


def test_post_form(base):
    async def scenario(pool, b):
        return await pool.post_form(b + "/anything", {"a": "1", "b": "二"})
    assert "echo:a=1&b=%E4%BA%8C" in _run(base, scenario)


def test_unreachable_page_raises(base):
    async def scenario(pool, b):
        await pool.get_html("http://127.0.0.1:9/")
    with pytest.raises(BrowserError):
        _run(base, scenario, timeout=5.0)
