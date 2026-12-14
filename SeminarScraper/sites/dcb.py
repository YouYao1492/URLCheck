"""DCB（財團法人生物技術開發中心）課程與研討會 — https://www.dcb.org.tw/post_categories/2

列表：`table.table-striped` 的每一列是「發佈日期 | 標題（連結到 /posts/N）」，依發佈日期由新到舊，分頁為 ?page=N。
      **列表上的日期是發佈日，不是活動日。**
詳情：標題在 `span.text-5`，內文在 `div.post-content`，活動日期／地點／主辦單位寫在內文的
      「日期｜2026 年 8 月 4 日」「地點：…」「主辦單位：…」這類自由文字中。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from ..dates import extract_registration, find_dates, first_date
from ..htmlutil import absolute_url, block_lines, clean_text, event_fields, get_soup, online_hint, summarize
from ..models import Seminar
from .base import Fetcher, SourceError, fetch_details, fetch_pages

MAX_PAGES = 3
POST_WINDOW_DAYS = 120      # 只看最近這麼多天內發佈的公告（活動通常在發佈後的幾週到幾個月內舉行）


@dataclass
class Item:
    title: str
    link: str
    posted: date | None


@dataclass
class Detail:
    title: str = ""
    start: date | None = None
    end: date | None = None
    location: str = ""
    organizer: str = ""
    description: str = ""
    reg_start: date | None = None
    reg_end: date | None = None


def parse_list(html: str, url: str) -> list[Item]:
    table = get_soup(html).select_one("table.table-striped")
    if table is None:
        raise SourceError("找不到列表表格 table.table-striped（網站可能改版）")
    items = []
    for tr in table.select("tbody tr"):
        cells = tr.find_all("td")
        a = tr.find("a", href=True)
        if len(cells) < 2 or a is None:
            continue
        items.append(Item(
            title=clean_text(a.get_text()),
            link=absolute_url(url, a["href"]),
            posted=first_date(cells[0].get_text()),
        ))
    return items


def parse_detail(html: str, url: str) -> Detail:
    soup = get_soup(html)
    content = soup.select_one("div.post-content")
    if content is None:
        raise SourceError("找不到內文 div.post-content（網站可能改版）")
    title_tag = soup.select_one("span.text-5") or soup.find("h1")
    title = clean_text(title_tag.get_text()) if title_tag else ""

    m = re.search(r"發佈日期\s*[:：]\s*(\S+)", soup.get_text(" "))
    posted = first_date(m.group(1)) if m else None

    lines = block_lines(content)
    start, end, location, organizer = event_fields(lines)
    if start is None:
        # 沒有「日期：」標籤：取內文中第一個不早於發佈日的日期
        dates = [d for d in find_dates(" ".join(lines)) if posted is None or d >= posted]
        start = dates[0] if dates else None
    reg_start, reg_end = extract_registration(" ".join(lines))
    return Detail(
        title=title, start=start, end=end, location=location, organizer=organizer,
        description=summarize(lines, drop=(title,)), reg_start=reg_start, reg_end=reg_end,
    )


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    base = url.split("?")[0]
    window_start = fetcher.today - timedelta(days=POST_WINDOW_DAYS)
    items = await fetch_pages(
        fetcher,
        lambda n: url if n == 1 else f"{base}?page={n}",
        parse_list,
        max_pages=MAX_PAGES,
        keep_going=lambda page: min((i.posted for i in page if i.posted), default=window_start) >= window_start,
    )
    items = [i for i in items if i.posted is None or i.posted >= window_start]

    seminars = []
    for item, d in await fetch_details(fetcher, items, lambda i: i.link, parse_detail):
        seminars.append(Seminar(
            title=(d.title if d and d.title else item.title),
            link=item.link,
            start=d.start if d else None,      # 列表日期是發佈日，詳情頁讀不到時寧可留空
            end=d.end if d else None,
            location=(d.location if d else "") or online_hint(item.title),
            organizer=d.organizer if d else "",
            reg_start=d.reg_start if d else None,
            reg_end=d.reg_end if d else None,
            description=d.description if d else "",
        ))
    return seminars
