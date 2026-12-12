"""DCB（財團法人生物技術開發中心）— https://www.dcb.org.tw/post_categories/2

列表上的日期可能是發布日；標題內若直接寫了日期，優先採用標題的日期。
"""
from __future__ import annotations

from ..dates import date_range, event_dates, extract_registration, first_date
from ..htmlutil import absolute_url, clean_text, describe, get_soup, truncate
from ..models import Seminar
from .base import Fetcher


def parse(html: str, url: str) -> list[Seminar]:
    soup = get_soup(html)
    seminars: list[Seminar] = []

    table = soup.find("table")
    if table:
        for row in table.find_all("tr")[1:]:
            cells = row.find_all("td")
            if len(cells) < 2:
                continue
            texts = [clean_text(c.get_text()) for c in cells]
            title = texts[1]
            if not title or title == "日期":
                continue
            link = ""
            for a in row.find_all("a"):
                if a.get("href"):
                    link = absolute_url(url, a["href"])
                    break
            start, end = event_dates(title, date_range(texts[0]))
            reg_start, reg_end = extract_registration(" ".join(texts))
            seminars.append(Seminar(
                title=title, start=start, end=end, link=link,
                reg_start=reg_start, reg_end=reg_end,
            ))
        return seminars

    # 沒有表格時的備援：class 含 post / news / event 的 li、div
    for item in soup.find_all(["li", "div"], class_=lambda c: c and any(
            k in c.lower() for k in ("post", "news", "event"))):
        text = clean_text(item.get_text())
        if not text:
            continue
        a = item.find("a")
        title = truncate(text)
        start, end = event_dates(title, (first_date(text), None))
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
