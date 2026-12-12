"""PhRMA events — https://phrma.org/events?page=1"""
from __future__ import annotations

from ..dates import extract_registration, first_date
from ..htmlutil import clean_text, describe, first_link, get_soup, heading_title, truncate
from ..models import Seminar
from .base import Fetcher


def parse(html: str, url: str) -> list[Seminar]:
    soup = get_soup(html)
    for el in soup.select("#your-privacy-choices, .cookie-consent, .privacy-banner, [class*='cookie']"):
        el.decompose()

    items = soup.find_all(["article", "div", "li"], class_=lambda c: c and any(
        k in c.lower() for k in ("event", "news", "card")))
    if not items:
        items = [i for i in soup.find_all(["div", "li"])
                 if first_date(clean_text(i.get_text())) and len(clean_text(i.get_text())) > 10]

    seminars: list[Seminar] = []
    for item in items:
        text = clean_text(item.get_text())
        if len(text) < 10:
            continue
        start = first_date(text)
        if not start:
            continue
        title = heading_title(item)
        if not title:
            a = item.find("a")
            title = clean_text(a.get_text()) if a else ""
        if not title:
            title = truncate(clean_text(text.replace(start.isoformat(), "")))
        if not title:
            continue
        reg_start, reg_end = extract_registration(text)
        seminars.append(Seminar(
            title=title, start=start,
            link=first_link(item, url),
            reg_start=reg_start, reg_end=reg_end,
            description=describe(text, title),
        ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
