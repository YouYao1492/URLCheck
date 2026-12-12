"""DIA Global Events — https://www.diaglobal.org/en/general/global-events"""
from __future__ import annotations

import re

from ..dates import date_range, extract_registration, find_dates, strip_dates
from ..htmlutil import clean_text, describe, find_location, first_link, get_soup, heading_title, truncate
from ..models import Seminar
from .base import Fetcher

def parse(html: str, url: str) -> list[Seminar]:
    soup = get_soup(html)
    blocks = soup.find_all(["div", "article"], class_=lambda c: c and any(
        k in c.lower() for k in ("event", "card", "item")))
    if not blocks:   # 備援：任何含日期的 div
        blocks = [d for d in soup.find_all("div") if find_dates(clean_text(d.get_text()))]

    seminars: list[Seminar] = []
    for block in blocks:
        text = clean_text(block.get_text())
        if len(text) < 10:
            continue
        start, end = date_range(text)
        if not start:
            continue
        title = heading_title(block)
        if not title:
            title = truncate(clean_text(re.sub(r"[-~]", " ", strip_dates(text))))
        if not title:
            continue
        reg_start, reg_end = extract_registration(text)
        seminars.append(Seminar(
            title=title, start=start, end=end,
            location=find_location(block.stripped_strings, exclude=title),
            link=first_link(block, url),
            reg_start=reg_start, reg_end=reg_end,
            description=describe(text, title),
        ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
