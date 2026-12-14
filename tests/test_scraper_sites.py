"""國際網站（DIA Global / PhRMA / ISPE / DIA Webinar）的 parser 測試。

這幾個網站目前沒有真實樣本頁，測試使用依 parser 邏輯手寫的 HTML；取得樣本頁後應改成 fixture 測試
（參考 tests/test_sites_taiwan.py）。
"""
from datetime import date

from SeminarScraper.sites import dia_global, dia_webinar, ispe, phrma

D = date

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
