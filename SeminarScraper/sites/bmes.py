"""BMES（台灣生物機電學會）— https://www.bmes.org.tw/seminar.php

注意：此頁面目前可能只有頁尾資訊、沒有活動列表；沒有活動時回傳空清單是正常情形。
"""
from __future__ import annotations

from ..dates import event_dates, extract_registration, first_date
from ..htmlutil import absolute_url, clean_text, describe, get_soup, truncate
from ..models import Seminar
from .base import Fetcher


def parse(html: str, url: str) -> list[Seminar]:
    soup = get_soup(html)
    seminars: list[Seminar] = []

    for table in soup.find_all("table"):
        for row in table.find_all("tr"):
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            texts = [clean_text(c.get_text()) for c in cells]
            combined = " ".join(texts)
            listed = (first_date(combined), None)
            if not listed[0]:
                continue
            a = row.find("a")
            title = texts[1] if len(texts) > 1 else texts[0]
            start, end = event_dates(title, listed)
            reg_start, reg_end = extract_registration(combined)
            seminars.append(Seminar(
                title=title, start=start, end=end,
                link=absolute_url(url, a.get("href", "")) if a else "",
                reg_start=reg_start, reg_end=reg_end,
            ))

    if not seminars:   # 沒有表格資料時，退而掃描帶日期的 li / div
        for item in soup.find_all(["li", "div"]):
            text = clean_text(item.get_text())
            listed = (first_date(text), None)
            if not listed[0] or len(text) < 10:
                continue
            a = item.find("a")
            title = truncate(text)
            start, end = event_dates(title, listed)
            reg_start, reg_end = extract_registration(text)
            seminars.append(Seminar(
                title=title, start=start, end=end,
                link=absolute_url(url, a.get("href", "")) if a else "",
                reg_start=reg_start, reg_end=reg_end,
                description=describe(text, title),
            ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
