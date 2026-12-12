from datetime import date

import pytest

from SeminarScraper.dates import (
    date_range, event_dates, extract_registration, find_dates, fmt_range, strip_dates,
)
from SeminarScraper.models import Seminar
from SeminarScraper.schema import HEADERS, from_row, is_overdue, match_keywords, to_row

D = date


@pytest.mark.parametrize("text,expected", [
    ("2026/08/13", [D(2026, 8, 13)]),
    ("2026-08-13", [D(2026, 8, 13)]),
    ("2026.8.3", [D(2026, 8, 3)]),
    ("2026年8月13日", [D(2026, 8, 13)]),
    ("8/13/2026", [D(2026, 8, 13)]),
    ("Sep 09, 2026 - Sep 11, 2026", [D(2026, 9, 9), D(2026, 9, 11)]),
    ("September 9, 2026", [D(2026, 9, 9)]),
    ("Market 5, 2026", []),                 # 不是月份
    ("foodec 5, 2026", []),
    ("ForumOct 5, 2026Details", [D(2026, 10, 5)]),   # HTML 文字被串在一起
    ("SEP 9, 2026", [D(2026, 9, 9)]),
    ("2026/13/45", []),                     # 不存在的日期
    ("", []),
])
def test_find_dates(text, expected):
    assert find_dates(text) == expected


def test_date_range_and_format():
    assert date_range("2026/09/10~2026/09/11") == (D(2026, 9, 10), D(2026, 9, 11))
    assert date_range("2026/09/11 ~ 2026/09/10") == (D(2026, 9, 10), D(2026, 9, 11))
    assert date_range("2026/09/10") == (D(2026, 9, 10), None)
    assert date_range("無日期") == (None, None)
    assert fmt_range(D(2026, 9, 10), D(2026, 9, 11)) == "2026-09-10 ~ 2026-09-11"
    assert fmt_range(D(2026, 9, 10), None) == "2026-09-10"
    assert fmt_range(None, None) == ""


def test_event_dates_prefers_title():
    fallback = (D(2026, 5, 1), None)
    assert event_dates("【2026/11/20】生技研討會", fallback) == (D(2026, 11, 20), None)
    assert event_dates("生技研討會", fallback) == fallback


def test_strip_dates():
    assert "2026" not in strip_dates("開會 2026/09/10 台北")


@pytest.mark.parametrize("text,start,end", [
    ("報名期間：2026/08/01 ~ 2026/08/20", D(2026, 8, 1), D(2026, 8, 20)),
    ("報名起迄 2026年8月1日至2026年8月20日", D(2026, 8, 1), D(2026, 8, 20)),
    ("報名截止日期：2026/09/01", None, D(2026, 9, 1)),
    ("報名開始：2026/08/01 報名截止：2026/09/01", D(2026, 8, 1), D(2026, 9, 1)),
    ("Registration deadline: Sep 20, 2026", None, D(2026, 9, 20)),
    ("Registration opens Aug 01, 2026", D(2026, 8, 1), None),
    ("活動日期 2026/09/10，歡迎報名", None, None),      # 沒有報名日期就不猜
    ("", None, None),
])
def test_extract_registration(text, start, end):
    assert extract_registration(text) == (start, end)


def test_match_keywords():
    kws = ("研討會", "course", "annual meeting", "forum")
    assert match_keywords("國際生技研討會", kws) == ["研討會"]
    assert match_keywords("Annual Meeting and Forum", kws) == ["annual meeting", "forum"]
    assert match_keywords("the discourse", kws) == []          # 單字邊界
    assert match_keywords("Short Course 101", kws) == ["course"]
    assert match_keywords("新聞稿", kws) == []


def test_is_overdue():
    today = D(2026, 8, 1)
    assert is_overdue(Seminar("a", start=D(2026, 7, 31)), today) is True
    assert is_overdue(Seminar("a", start=D(2026, 8, 1)), today) is False       # 當天不算逾期
    assert is_overdue(Seminar("a", start=D(2026, 7, 30), end=D(2026, 8, 2)), today) is False   # 看結束日
    assert is_overdue(Seminar("a"), today) is None


def test_row_roundtrip():
    s = Seminar(
        title="生技研討會", organizer="某學會", start=D(2026, 9, 10), end=D(2026, 9, 11),
        location="台北", reg_start=D(2026, 8, 1), reg_end=D(2026, 9, 1),
        description="描述", link="https://x.test/a", source="TCHE",
    )
    row = to_row(s, ("研討會",), D(2026, 8, 1))
    assert len(row) == len(HEADERS) == 12
    assert row[2] == "2026-09-10 ~ 2026-09-11"
    assert row[4:6] == ["2026-08-01", "2026-09-01"]
    assert row[9:] == ["是", "研討會", "否"]
    assert from_row(row) == s


def test_row_missing_values():
    row = to_row(Seminar(title="公告"), ("研討會",), D(2026, 8, 1))
    assert row[2] == "" and row[3] == "未提供" and row[9:] == ["否", "", ""]
    back = from_row(row)
    assert back.location == "" and back.start is None
    assert from_row(["只有標題"]).title == "只有標題"     # 欄位不足也能還原
