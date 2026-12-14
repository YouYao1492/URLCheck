"""日期解析：中、英文常見格式，以及報名起訖日期。"""
from __future__ import annotations

import re
from datetime import date, timedelta

_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff"), None)   # 零寬字元（TRPMA 的日期裡就有）


def normalize_text(text: str | None) -> str:
    """移除零寬字元，把不斷行空白、全形空白換成一般空白（保留換行）。"""
    if not text:
        return ""
    return text.translate(_INVISIBLE).replace("\xa0", " ").replace("\u3000", " ")


_NUMERIC = (
    # (pattern, (year_idx, month_idx, day_idx), year_offset)
    (re.compile(r"(?<!\d)(20\d{2})[/\-.](\d{1,2})[/\-.](\d{1,2})(?!\d)"), (0, 1, 2), 0),
    (re.compile(r"(?<!\d)(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})(?!\d)\s*日?"), (0, 1, 2), 0),
    (re.compile(r"(?<![\d/])(\d{1,2})/(\d{1,2})/(20\d{2})(?!\d)"), (2, 0, 1), 0),            # M/D/YYYY
    # 民國年：115年12月18日、115/12/18、115.12.18（民國 + 1911 = 西元）
    (re.compile(r"(?<!\d)(1[0-4]\d)\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})(?!\d)\s*日?"), (0, 1, 2), 1911),
    (re.compile(r"(?<![\d/.])(1[0-4]\d)[/.](\d{1,2})[/.](\d{1,2})(?![\d/.])"), (0, 1, 2), 1911),
)

_MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
# 英文日期：明確比對月份名稱（不用前置字母檢查，因為 HTML 區塊文字常被串成 "ForumOct 5, 2026"）。
# 月份必須大寫開頭（Oct / OCT / October），所以 "Market 5, 2026"、"foodec 5, 2026" 不會誤判。
_ENGLISH = re.compile(
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?,?\s*(20\d{2})(?!\d)",
    re.I,
)


def _make(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _spans(text: str) -> list[tuple[int, int, date]]:
    text = normalize_text(text)
    found: list[tuple[int, int, date]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(start < fe and fs < end for fs, fe, _ in found)

    for pattern, (yi, mi, di), offset in _NUMERIC:
        for m in pattern.finditer(text):
            g = m.groups()
            d = _make(int(g[yi]) + offset, int(g[mi]), int(g[di]))
            if d and not overlaps(m.start(), m.end()):
                found.append((m.start(), m.end(), d))

    for m in _ENGLISH.finditer(text):
        if not m.group(1)[0].isupper():
            continue
        month = _MONTHS.get(m.group(1).lower())
        if not month:
            continue
        d = _make(int(m.group(3)), month, int(m.group(2)))
        if d and not overlaps(m.start(), m.end()):
            found.append((m.start(), m.end(), d))

    found.sort(key=lambda item: item[0])
    return found


def find_dates(text: str | None) -> list[date]:
    """依出現順序回傳文字中所有有效日期。

    支援 2026/08/13、2026-08-13、2026.08.13、2026年8月13日、8/13/2026、Sep 09, 2026、September 9, 2026。
    """
    return [d for _, _, d in _spans(text)] if text else []


def strip_dates(text: str) -> str:
    """移除文字中所有可辨識的日期字串（其餘原樣保留）。"""
    text = normalize_text(text)
    out, last = [], 0
    for start, end, _ in _spans(text):
        out.append(text[last:start])
        out.append(" ")
        last = end
    out.append(text[last:])
    return "".join(out)


_MONTH_DAY = re.compile(r"(?<![\d/.:])(\d{1,2})\s*[/月]\s*(\d{1,2})(?![\d/.:])\s*日?")


def infer_year(month: int, day: int, ref: date) -> date | None:
    """只知道月/日時，用參考日期（通常是公告發布日）推算年份：取不早於「參考日前 31 天」的最近一次。"""
    for year in (ref.year, ref.year + 1):
        d = _make(year, month, day)
        if d and d >= ref - timedelta(days=31):
            return d
    return None


def find_month_days(text: str | None, ref: date) -> list[date]:
    """找出沒有年份的「11/25」「12月17日」，依 ref 推算年份。已經是完整日期的部分會先排除。"""
    rest = strip_dates(text or "")
    out = []
    for m in _MONTH_DAY.finditer(rest):
        d = infer_year(int(m.group(1)), int(m.group(2)), ref)
        if d:
            out.append(d)
    return out


def first_date(text: str | None) -> date | None:
    dates = find_dates(text)
    return dates[0] if dates else None


def date_range(text: str | None) -> tuple[date | None, date | None]:
    """文字中第一個與最後一個日期視為起訖；只有一個日期時 end 為 None。"""
    dates = find_dates(text)
    if not dates:
        return None, None
    start, end = dates[0], dates[-1]
    if end == start:
        return start, None
    return (start, end) if start < end else (end, start)


def event_dates(
    title: str, fallback: tuple[date | None, date | None]
) -> tuple[date | None, date | None]:
    """標題內若直接寫了日期，視為實際活動日期；否則使用列表上的日期（可能只是發布日）。"""
    start, end = date_range(title)
    return (start, end) if start else fallback


def fmt_date(d: date | None) -> str:
    return d.isoformat() if d else ""


def fmt_range(start: date | None, end: date | None) -> str:
    if not start:
        return ""
    if end and end != start:
        return f"{start.isoformat()} ~ {end.isoformat()}"
    return start.isoformat()


# ---------------- 報名起訖 ----------------
_REG_RANGE = re.compile(r"報名\s*(?:期間|日期|時間|起迄)")
_REG_END = re.compile(
    r"報名\s*(?:截止|結束|至|期限)(?:\s*(?:日期|時間|日))?|截止\s*(?:報名|日期)|網路報名截止(?:日期)?"
    r"|registration\s+(?:deadline|closes?)|register\s+by",
    re.I,
)
_REG_START = re.compile(r"報名\s*(?:開始|起始|起)(?:\s*(?:日期|時間|日))?|registration\s+opens?", re.I)
_WINDOW = 40


def extract_registration(text: str | None) -> tuple[date | None, date | None]:
    """從文字中盡力找出報名開始／截止日；找不到就回傳 None（不猜測）。"""
    if not text:
        return None, None
    start = end = None

    m = _REG_RANGE.search(text)
    if m:
        ds = find_dates(text[m.end(): m.end() + 60])
        if len(ds) >= 2:
            start, end = min(ds[0], ds[1]), max(ds[0], ds[1])

    if end is None:
        for m in _REG_END.finditer(text):
            d = first_date(text[m.end(): m.end() + _WINDOW])
            if d:
                end = d
                break
    if start is None:
        for m in _REG_START.finditer(text):
            d = first_date(text[m.end(): m.end() + _WINDOW])
            if d:
                start = d
                break
    return start, end
