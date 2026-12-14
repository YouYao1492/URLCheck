"""HTTP 優先、必要時改用瀏覽器的決策邏輯（假瀏覽器），以及用真瀏覽器跑完整流程。"""
import asyncio
import importlib
from datetime import date

import pytest

from core.browser import BrowserError
from SeminarScraper.config import Settings
from SeminarScraper.runner import SiteSpec, run, scrape_all
from SeminarScraper.schema import HEADERS
from tests.fakes import FakeSheets

from tests.helpers import constant_transport, fixture, route, routes_transport

LIST, DETAIL = fixture("tche", "list"), fixture("tche", "detail")
ROUTES = {"D100011": DETAIL, "/list": LIST}
EMPTY_TABLE = ("<html><body><table id='cntPlaceHolder_GridView1'>"
               "<tr><th>活動日期</th><th>活動名稱</th></tr></table></body></html>")
SHELL = "<html><head><title>list</title></head><body><div id='app'></div><script>/* js */</script></body></html>"
CHALLENGE = "<html><head><title>Just a moment...</title></head><body>Checking your browser</body></html>"
URL = "https://site.test/list"
TODAY = date(2026, 12, 12)


class FakeBrowser:
    """依網址關鍵字回應頁面的假瀏覽器；error 不為 None 時一律拋出 BrowserError。"""

    def __init__(self, routes=None, error=None):
        self.routes, self.error, self.calls, self.closed = routes or ROUTES, error, [], False

    async def get_html(self, url, *, wait_selector=None, scroll=False):
        self.calls.append((url, wait_selector, scroll))
        if self.error:
            raise BrowserError(self.error)
        html = route(self.routes, url)
        if html is None:
            raise BrowserError(f"HTTP 404：{url}")
        return html

    async def post_form(self, url, data):
        raise AssertionError("不應被呼叫")

    async def close(self):
        self.closed = True


def spec(key="tche", fetch="auto", **kw):
    module = importlib.import_module(f"SeminarScraper.sites.{key}")
    return SiteSpec(key, key.upper(), "主辦", URL, module.scrape, fetch=fetch, **kw)


def settings(**kw):
    base = dict(request_delay=0.0, retry_backoff=0.0, max_retries=1, write_delay=0.0)
    base.update(kw)
    return Settings(**base)


def scrape(site, tr, browser, **kw):
    (result,) = asyncio.run(scrape_all([site], settings(**kw), tr, browser, TODAY))
    return result


def good_transport(counter=None):
    return routes_transport(ROUTES, counter=counter)


def test_http_success_never_starts_browser():
    fb = FakeBrowser()
    r = scrape(spec(), good_transport(), fb)
    assert r.status == "ok" and r.mode == "http" and len(r.seminars) == 1 and fb.calls == []
    assert fb.closed                                  # 結束後一定關閉


@pytest.mark.parametrize("transport,why", [
    (constant_transport(403, "forbidden"), "被擋（403）"),
    (constant_transport(503, "unavailable"), "伺服器錯誤"),
    (constant_transport(200, CHALLENGE), "HTTP 200 但是驗證頁"),
    (constant_transport(200, SHELL), "JS 空殼：頁面結構不符"),
])
def test_auto_falls_back_to_browser(transport, why):
    fb = FakeBrowser()
    r = scrape(spec(wait_for="table", scroll=True), transport, fb)
    assert r.status == "ok" and r.mode == "browser", why
    assert r.seminars[0].title == "醫療品質改善實務分享研討會"
    assert r.seminars[0].reg_end == date(2026, 12, 16)          # 詳情頁也經由瀏覽器取得
    assert "改用 browser 成功" in r.message and "http：" in r.message
    assert fb.calls[0] == (URL, "table", True)                  # 站台設定的 wait_for / scroll 有傳給瀏覽器
    assert len(fb.calls) == 2                                   # 列表 + 詳情


def test_http_mode_never_uses_browser():
    fb = FakeBrowser()
    r = scrape(spec(fetch="http"), constant_transport(403, "no"), fb)
    assert r.status == "failed" and fb.calls == []


def test_browser_mode_skips_http():
    hits, fb = [], FakeBrowser()
    r = scrape(spec(fetch="browser"), good_transport(hits), fb)
    assert r.status == "ok" and r.mode == "browser" and hits == []


def test_zero_results_over_http_retries_with_browser():
    fb = FakeBrowser()
    r = scrape(spec(), routes_transport({"/list": EMPTY_TABLE}), fb)
    assert r.mode == "browser" and len(r.seminars) == 1 and fb.calls
    assert "http：解析出 0 筆" in r.message


def test_legitimately_empty_page_is_ok_even_if_browser_unavailable():
    fb = FakeBrowser(error="無法啟動瀏覽器：沒裝 chromium")
    r = scrape(spec(), routes_transport({"/list": EMPTY_TABLE}), fb)
    assert r.status == "ok" and r.seminars == [] and r.mode == "http"


def test_both_modes_failing_reports_both_reasons():
    fb = FakeBrowser(error="被防爬蟲驗證頁擋住")
    r = scrape(spec(), constant_transport(403, "no"), fb)
    assert r.status == "failed"
    assert "http：" in r.message and "browser：" in r.message and "防爬蟲" in r.message


def test_browser_disabled():
    r = scrape(spec(fetch="browser"), good_transport(), None, browser_enabled=False)
    assert r.status == "failed" and "已停用" in r.message
    r = scrape(spec(fetch="auto"), constant_transport(403, "no"), None, browser_enabled=False)
    assert r.status == "failed" and "browser" not in r.message          # 不會嘗試瀏覽器


# ---------------- 真實瀏覽器：完整流程 ----------------
def _live_run(path, **kw):
    pytest.importorskip("playwright")
    from tests.localsite import start_server
    server, base = start_server()
    try:
        fake = FakeSheets()
        fake.put("S", "研討會", [["研討會", 0], HEADERS])
        module = importlib.import_module("SeminarScraper.sites.tche")
        site = SiteSpec("tche", "TCHE", "台灣臨床研究倫理學會", base + path, module.scrape,
                        fetch="auto", wait_for="table")
        code = run(Settings(spreadsheet_id="S", sheet_name="研討會", request_delay=0.0, retry_backoff=0.0,
                            max_retries=0, write_delay=0.0, challenge_wait=10.0, **kw),
                   fake, sites=[site], today=TODAY)
        return code, fake.grids[("S", "研討會")]
    finally:
        server.shutdown()


@pytest.mark.parametrize("path", ["/js", "/challenge"])
def test_real_browser_end_to_end(path):
    code, grid = _live_run(path)
    if code != 0 and not any(r and r[0] == "JS 渲染研討會" for r in grid):
        # 沒有可用瀏覽器時略過（有瀏覽器卻失敗則會在下方斷言失敗）
        try:
            asyncio.run(_probe())
        except BrowserError as exc:
            pytest.skip(str(exc))
    assert code == 0
    row = grid[2]
    assert row[0] == "JS 渲染研討會" and row[1] == "某學會" and row[2] == "2026-12-20" and row[3] == "台北" and row[8] == "TCHE"


async def _probe():
    from core.browser import BrowserPool
    pool = BrowserPool()
    try:
        await pool._ensure()
    finally:
        await pool.close()
