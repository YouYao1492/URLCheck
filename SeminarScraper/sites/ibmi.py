"""IBMI（生醫產業創新推動方案）— https://ibmi.taiwan-healthcare.org/

目前網站無法存取，config 中已停用。
"""
from __future__ import annotations

from ..dates import extract_registration, first_date
from ..htmlutil import absolute_url, clean_text, describe, get_soup, truncate
from ..models import Seminar
from .base import Fetcher


def parse(html: str, url: str) -> list[Seminar]:
    seminars: list[Seminar] = []
    for item in get_soup(html).find_all(["li", "div", "article"]):
        text = clean_text(item.get_text())
        if len(text) < 10:
            continue
        start, end = first_date(text), None
        if not start:
            continue
        a = item.find("a")
        title = truncate(text)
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
