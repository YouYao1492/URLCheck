"""試算表欄位定義，以及 Seminar <-> 表格列的轉換、研討會分類、逾期判斷。"""
from __future__ import annotations

import re
from datetime import date

from .dates import find_dates, fmt_date, fmt_range
from .models import Seminar

HEADERS = [
    "活動名稱", "主辦單位", "實際活動日期", "實際活動地點", "報名開始", "報名截止",
    "活動描述", "詳情連結", "來源網站", "是否研討會", "匹配關鍵詞", "是否逾期",
]
BASE_COLUMNS = 9          # A~I：爬蟲取得的資料
TOTAL_COLUMNS = len(HEADERS)   # A~L：含計算欄位
NO_LOCATION = "未提供"


def match_keywords(text: str, keywords: tuple[str, ...]) -> list[str]:
    """回傳命中的關鍵詞（依設定順序）。英文詞用單字邊界，中文詞用子字串。"""
    hits: list[str] = []
    low = text.casefold()
    for kw in keywords:
        k = kw.casefold()
        if not k:
            continue
        if k.isascii():
            found = re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", low)
        else:
            found = k in low
        if found:
            hits.append(kw)
    return hits


def is_overdue(s: Seminar, today: date) -> bool | None:
    """活動（結束日，沒有則開始日）早於今天為逾期；沒有日期則無法判斷（None）。"""
    last = s.end or s.start
    return None if last is None else last < today


def to_row(s: Seminar, keywords: tuple[str, ...], today: date) -> list[str]:
    hits = match_keywords(f"{s.title} {s.description}", keywords)
    overdue = is_overdue(s, today)
    return [
        s.title,
        s.organizer,
        fmt_range(s.start, s.end),
        s.location or NO_LOCATION,
        fmt_date(s.reg_start),
        fmt_date(s.reg_end),
        s.description,
        s.link,
        s.source,
        "是" if hits else "否",
        "、".join(hits),
        "" if overdue is None else ("是" if overdue else "否"),
    ]


def from_row(row: list) -> Seminar:
    """把試算表上的一列還原成 Seminar（用來保留暫時抓不到的來源的舊資料）。"""
    cells = [str(c).strip() if c is not None else "" for c in row]
    cells += [""] * (TOTAL_COLUMNS - len(cells))
    dates = find_dates(cells[2])
    reg_start = find_dates(cells[4])
    reg_end = find_dates(cells[5])
    return Seminar(
        title=cells[0],
        organizer=cells[1],
        start=dates[0] if dates else None,
        end=dates[-1] if len(dates) > 1 else None,
        location="" if cells[3] == NO_LOCATION else cells[3],
        reg_start=reg_start[0] if reg_start else None,
        reg_end=reg_end[0] if reg_end else None,
        description=cells[6],
        link=cells[7],
        source=cells[8],
    )
