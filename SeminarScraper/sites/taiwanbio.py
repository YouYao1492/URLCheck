"""Taiwan BIO（台灣生物產業發展協會）— https://taiwanbio.org.tw/zhtw/news/list

這是「最新消息」列表，列表上的日期多半是發布日；標題內若直接寫了日期，優先採用標題的日期。
"""
from __future__ import annotations

from ..dates import event_dates, extract_registration, first_date
from ..htmlutil import absolute_url, clean_text, describe, get_soup, truncate
from ..models import Seminar
from .base import Fetcher


def parse(html: str, url: str) -> list[Seminar]:
    soup = get_soup(html)
    items = soup.find_all("li") or soup.find_all(
        "div", class_=lambda c: c and any(k in c.lower() for k in ("news", "list", "item")))

    seminars: list[Seminar] = []
    for item in items:
        text = clean_text(item.get_text())
        if len(text) < 5:
            continue
        listed = (first_date(text), None)
        if not listed[0]:
            continue          # 只保留有日期的項目（排除導覽選單）

        a = item.find("a")
        link = absolute_url(url, a.get("href", "")) if a else ""
        if "javascript:" in link:
            continue

        title = clean_text(a.get_text()) if a else ""
        if not title:
            title = truncate(text.replace(listed[0].isoformat(), "").strip())
        if not title:
            continue

        start, end = event_dates(title, listed)
        reg_start, reg_end = extract_registration(text)
        seminars.append(Seminar(
            title=title, start=start, end=end, link=link,
            reg_start=reg_start, reg_end=reg_end,
            description=describe(text, title),
        ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
