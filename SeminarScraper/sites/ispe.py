"""ISPE — https://ispe.org/（從首頁的連結中找 conference / webinar / training）"""
from __future__ import annotations

from ..dates import extract_registration, first_date
from ..htmlutil import absolute_url, clean_text, find_location, get_soup, truncate
from ..models import Seminar
from .base import Fetcher

_SKIP_HREF = ("login", "signup", "register", "contact", "about", "privacy")
_EVENT_HREF = ("conference", "webinar", "training", "course", "event", "annual")
_EVENT_TEXT = ("conference", "webinar", "training", "course", "annual meeting", "expo")


def parse(html: str, url: str) -> list[Seminar]:
    soup = get_soup(html)
    for el in soup.select(".cookie-consent, .privacy-banner, [class*='cookie'], [id*='cookie']"):
        el.decompose()

    seminars: list[Seminar] = []
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        text = clean_text(a.get_text())
        if len(text) < 5 or "javascript:" in href or "#" in href:
            continue
        low_href = href.lower()
        if any(w in low_href for w in _SKIP_HREF):
            continue
        if not (any(w in low_href for w in _EVENT_HREF) or any(w in text.lower() for w in _EVENT_TEXT)):
            continue

        parent = a.parent
        context = clean_text(parent.get_text()) if parent else ""
        start = first_date(context)
        if not start and parent is not None and parent.parent is not None:
            start = first_date(clean_text(parent.parent.get_text()))

        location = find_location(parent.stripped_strings, exclude=text) if parent else ""
        reg_start, reg_end = extract_registration(context)
        seminars.append(Seminar(
            title=truncate(text), start=start,
            location=location,
            link=absolute_url(url, href),
            reg_start=reg_start, reg_end=reg_end,
        ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
