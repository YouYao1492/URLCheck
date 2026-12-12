"""TRPMA（台灣研發型生技新藥發展協會）— https://trpma.org.tw/cmn/events

表格欄位：日期 | 名稱 | 主辦單位 | 地點
"""
from __future__ import annotations

from ..dates import date_range, extract_registration
from ..htmlutil import absolute_url, clean_text, get_soup
from ..models import Seminar
from .base import Fetcher, SourceError


def parse(html: str, url: str) -> list[Seminar]:
    table = get_soup(html).find("table")
    if not table:
        raise SourceError("找不到活動表格（網站可能改版）")

    seminars: list[Seminar] = []
    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td")
        if len(cells) < 2:
            continue
        texts = [clean_text(c.get_text()) for c in cells]
        title = texts[1]
        if not title:
            continue
        link = ""
        for a in row.find_all("a"):
            if a.get("href"):
                link = absolute_url(url, a["href"])
                break
        start, end = date_range(texts[0])
        reg_start, reg_end = extract_registration(" ".join(texts))
        seminars.append(Seminar(
            title=title,
            organizer=texts[2] if len(texts) > 2 else "",
            start=start, end=end,
            location=texts[3] if len(texts) > 3 else "",
            reg_start=reg_start, reg_end=reg_end,
            link=link,
        ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
