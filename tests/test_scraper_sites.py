import asyncio
from datetime import date
from urllib.parse import parse_qs

import httpx
import pytest

from SeminarScraper.config import Settings
from SeminarScraper.sites import bmes, dcb, dia_global, dia_webinar, ispe, phrma, taiwanbio, tche, tmhima, trpma
from SeminarScraper.sites.base import Fetcher, SourceError

D = date


def test_tche():
    html = """<table>
    <tr><th>活動日期</th><th>活動名稱</th><th>地點</th><th>詳細</th><th>報名</th></tr>
    <tr><td>2026/09/10~2026/09/11</td><td>臨床試驗倫理研討會</td><td>台北</td>
        <td><a href="/view?id=1">詳細</a></td><td><a href="/register?id=1">報名</a></td></tr>
    <tr><td>2026/10/01</td><td>倫理講座 報名截止：2026/09/20</td><td>12</td>
        <td><a href="/view?id=2">詳細</a></td><td></td></tr>
    <tr><td>只有兩格</td><td>略過</td></tr>
    </table>"""
    a, b = tche.parse(html, "https://tche.test/list")
    assert (a.title, a.start, a.end, a.location) == ("臨床試驗倫理研討會", D(2026, 9, 10), D(2026, 9, 11), "台北")
    assert a.link == "https://tche.test/view?id=1"          # 優先詳情連結
    assert b.location == "" and b.reg_end == D(2026, 9, 20) and b.start == D(2026, 10, 1)


def test_tche_layout_change_raises():
    with pytest.raises(SourceError):
        tche.parse("<html><body><p>維護中</p></body></html>", "https://tche.test/list")


def test_dcb_prefers_date_in_title():
    html = """<table><tr><th>日期</th><th>標題</th></tr>
    <tr><td>2026-05-01</td><td><a href="/p/1">【2026/11/20】生技產業研討會</a></td></tr>
    <tr><td>2026-08-02</td><td><a href="/p/2">一般公告</a></td></tr></table>"""
    a, b = dcb.parse(html, "https://dcb.test/cat/2")
    assert a.start == D(2026, 11, 20) and a.link == "https://dcb.test/p/1"
    assert b.start == D(2026, 8, 2)


def test_trpma_columns():
    html = """<table><tr><th>日期</th><th>名稱</th><th>主辦單位</th><th>地點</th></tr>
    <tr><td>2026/10/15</td><td><a href="/e/1">新藥論壇</a></td><td>某某協會</td><td>南港展覽館</td></tr></table>"""
    (s,) = trpma.parse(html, "https://trpma.test/cmn/events")
    assert (s.title, s.organizer, s.location, s.start) == ("新藥論壇", "某某協會", "南港展覽館", D(2026, 10, 15))
    assert s.link == "https://trpma.test/e/1"


def test_taiwanbio_skips_nav_and_js_links():
    html = """<ul>
    <li><a href="/news/1">2026生技論壇</a> 2026/09/09</li>
    <li><a href="javascript:void(0)">假連結 2026/01/01</a></li>
    <li><a href="/home">首頁</a></li></ul>"""
    (s,) = taiwanbio.parse(html, "https://tb.test/zhtw/news/list")
    assert s.title == "2026生技論壇" and s.start == D(2026, 9, 9) and s.link == "https://tb.test/news/1"


def test_bmes_empty_page_is_ok():
    assert bmes.parse("<html><body><footer>地址 電話</footer></body></html>", "https://b.test/") == []


def test_bmes_table():
    html = "<table><tr><td>2026/12/01</td><td><a href='/s/1'>生醫電子研討會</a></td></tr></table>"
    (s,) = bmes.parse(html, "https://b.test/seminar.php")
    assert s.title == "生醫電子研討會" and s.start == D(2026, 12, 1)


def test_dia_global_range_and_location():
    html = """<body><div class="event-card"><h3>DIA 2026 Global Annual Meeting</h3>
    <p>Jun 14, 2026 - Jun 18, 2026</p><p>Philadelphia, PA</p><a href="/en/events/dia2026">Register</a></div></body>"""
    (s,) = dia_global.parse(html, "https://dia.test/en/general/global-events")
    assert s.title == "DIA 2026 Global Annual Meeting"
    assert (s.start, s.end) == (D(2026, 6, 14), D(2026, 6, 18))
    assert s.location == "Philadelphia, PA"
    assert s.link == "https://dia.test/en/events/dia2026"


def test_phrma_ignores_cookie_banner():
    html = """<div class="cookie-banner">We use cookies Jan 01, 2026</div>
    <div class="event-item"><h3>PhRMA Policy Forum</h3><span>Oct 5, 2026</span><a href="/events/forum">Details</a></div>"""
    (s,) = phrma.parse(html, "https://phrma.test/events")
    assert s.title == "PhRMA Policy Forum" and s.start == D(2026, 10, 5)


def test_ispe_filters_links():
    html = """<nav><a href="/about-us">About ISPE Training</a><a href="/login">Course login</a></nav>
    <div><a href="/conferences/annual-meeting">ISPE Annual Meeting</a>
    <span>Nov 03, 2026</span> <span>Orlando, FL</span></div>"""
    (s,) = ispe.parse(html, "https://ispe.test/")
    assert s.title == "ISPE Annual Meeting" and s.start == D(2026, 11, 3) and s.location == "Orlando, FL"


def test_dia_webinar_is_online():
    html = """<div class="webinar-item"><h4>Regulatory Update</h4><span>2026-09-09</span>
    <a href="/w/1">View</a></div>"""
    (s,) = dia_webinar.parse(html, "https://dia.test/en/course-listing/webinar/listing")
    assert s.location == "線上" and s.start == D(2026, 9, 9) and s.link == "https://dia.test/w/1"


# ---------------- TMHIMA（ASP.NET postback）----------------
LIST_HTML = """<form action="./D102.aspx"><input type="hidden" id="__VIEWSTATE" value="VS">
<input type="hidden" id="__EVENTVALIDATION" value="EV"><input type="hidden" id="__VIEWSTATEGENERATOR" value="GEN">
<table id="ctl00_GridView1"><tr class="head"><th>活動</th></tr>
<tr class="row"><td><a id="ctl00_GridView1_ctl02_link_actname" href="javascript:__doPostBack('T$1','')">病歷研討會</a></td></tr>
<tr class="altrow"><td><a id="ctl00_GridView1_ctl03_link_actname" href="javascript:__doPostBack('T$2','')">第二場工作坊</a></td></tr>
</table></form>"""

DETAIL_HTML = """<html><head><meta name="description" content="活動簡介"></head><body>
<form action="D103.aspx?id=5">報名截止：2026/09/01
<table><tr><th>天數</th><th>日期</th><th>地點</th></tr>
<tr><td>1</td><td>2026/09/12</td><td>台大醫院</td></tr></table></form></body></html>"""


def test_tmhima_parse_list_includes_alternating_rows():
    page = tmhima.parse_list(LIST_HTML)
    assert page.entries == [("病歷研討會", "T$1"), ("第二場工作坊", "T$2")]
    assert page.fields["__VIEWSTATE"] == "VS"


def test_tmhima_missing_form_raises():
    with pytest.raises(SourceError):
        tmhima.parse_list("<html><body>維護中</body></html>")


def test_tmhima_parse_detail():
    d = tmhima.parse_detail(DETAIL_HTML, "https://tm.test/publicUI/D/D102.aspx")
    assert d.start == D(2026, 9, 12) and d.location == "台大醫院"
    assert d.link == "https://tm.test/publicUI/D/D103.aspx?id=5"
    assert d.reg_end == D(2026, 9, 1) and d.description == "活動簡介"


def _scrape_tmhima(handler):
    settings = Settings(request_delay=0.0, retry_backoff=0.0, max_retries=0)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await tmhima.scrape(Fetcher(client, settings), "https://tm.test/D102.aspx")
    return asyncio.run(go())


def test_tmhima_scrape_posts_each_event():
    posted = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, text=LIST_HTML, headers={"content-type": "text/html"})
        form = parse_qs(req.content.decode())
        posted.append(form["__EVENTTARGET"][0])
        assert form["__VIEWSTATE"] == ["VS"] and form["__EVENTVALIDATION"] == ["EV"]
        return httpx.Response(200, text=DETAIL_HTML, headers={"content-type": "text/html"})

    seminars = _scrape_tmhima(handler)
    assert posted == ["T$1", "T$2"]
    assert [s.title for s in seminars] == ["病歷研討會", "第二場工作坊"]
    assert all(s.start == D(2026, 9, 12) for s in seminars)


def test_tmhima_partial_detail_failure_keeps_title():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, text=LIST_HTML, headers={"content-type": "text/html"})
        if "T%241" in req.content.decode():
            return httpx.Response(500)
        return httpx.Response(200, text=DETAIL_HTML, headers={"content-type": "text/html"})

    first, second = _scrape_tmhima(handler)
    assert first.title == "病歷研討會" and first.start is None      # 保留標題
    assert second.start == D(2026, 9, 12)


def test_tmhima_all_details_failing_raises():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.method == "GET":
            return httpx.Response(200, text=LIST_HTML, headers={"content-type": "text/html"})
        return httpx.Response(500)

    with pytest.raises(SourceError):
        _scrape_tmhima(handler)
