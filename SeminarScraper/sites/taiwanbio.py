"""Taiwan BIO（社團法人台灣生物產業發展協會）最新消息 — https://taiwanbio.org.tw/zhtw/news/list

列表：`ul.news-list li.item`，每筆有 span.date（發佈日）與 h4.title（連結到 /zhtw/news/detail/N），
      依發佈日由新到舊，分頁為 /zhtw/news/list/N。**這是「最新消息」，不全是活動**（還有公告、選舉、新聞稿），
      所以先用標題判斷是否像活動，再抓詳情頁。
詳情：`div.news-detail` 的 h2.title、span.date、div.news-content；活動時間／地點／主辦單位寫在內文的
      「活動時間：」「時間：」「活動地點：」「主辦單位：」。標題常只有月日（「11/25」「9/3(四)」），
      會用發佈日推算年份。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from ..dates import date_range, event_dates, extract_registration, find_month_days, first_date
from ..htmlutil import absolute_url, block_lines, clean_text, event_fields, get_soup, online_hint, summarize
from ..models import Seminar
from .base import Fetcher, SourceError, fetch_details, fetch_pages

MAX_PAGES = 4
POST_WINDOW_DAYS = 120

_EVENT_CUES = re.compile(
    r"報名|研討會|論壇|講座|說明會|工作坊|座談|課程|培訓|交流會|大會|會議|開會通知|小聚"
    r"|webinar|seminar|workshop|forum|summit|symposium|conference", re.I)
_NOT_EVENT = re.compile(r"生協動態|新聞稿|當選公告|選舉公告|【重要公告】|【公告】")


@dataclass
class Item:
    title: str
    link: str
    posted: date | None


@dataclass
class Detail:
    title: str = ""
    posted: date | None = None
    start: date | None = None
    end: date | None = None
    location: str = ""
    organizer: str = ""
    description: str = ""
    reg_start: date | None = None
    reg_end: date | None = None


def looks_like_event(title: str) -> bool:
    return bool(_EVENT_CUES.search(title)) and not _NOT_EVENT.search(title)


def title_dates(title: str, posted: date | None) -> tuple[date | None, date | None]:
    """標題中的活動日期：有完整日期就用；只有月日（11/25）則以發佈日推算年份。"""
    start, end = event_dates(title, (None, None))
    if start or posted is None:
        return start, end
    days = find_month_days(title, posted)
    return (days[0], None) if days else (None, None)


def parse_list(html: str, url: str) -> list[Item]:
    ul = get_soup(html).select_one("ul.news-list")
    if ul is None:
        raise SourceError("找不到消息列表 ul.news-list（網站可能改版）")
    items = []
    for li in ul.select("li.item"):
        a = li.find("a", href=True)
        title = li.select_one(".title")
        if a is None or title is None:
            continue
        date_tag = li.select_one(".date")
        items.append(Item(
            title=clean_text(title.get_text()),
            link=absolute_url(url, a["href"]),
            posted=first_date(date_tag.get_text()) if date_tag else None,
        ))
    return items


def parse_detail(html: str, url: str) -> Detail:
    box = get_soup(html).select_one("div.news-detail")
    if box is None:
        raise SourceError("找不到內文 div.news-detail（網站可能改版）")
    title_tag, date_tag, content = box.select_one(".title"), box.select_one(".date"), box.select_one(".news-content")
    if content is None:
        raise SourceError("找不到內文 div.news-content（網站可能改版）")
    title = clean_text(title_tag.get_text()) if title_tag else ""
    posted = first_date(date_tag.get_text()) if date_tag else None

    lines = block_lines(content)
    start, end, location, organizer = event_fields(lines)
    if start is None:
        start, end = title_dates(title, posted)
    reg_start, reg_end = extract_registration(" ".join(lines))
    return Detail(
        title=title, posted=posted, start=start, end=end, location=location, organizer=organizer,
        description=summarize(lines, drop=(title,)), reg_start=reg_start, reg_end=reg_end,
    )


def _page_url(url: str, n: int) -> str:
    base = re.sub(r"/\d+/?$", "", url.split("?")[0].rstrip("/"))
    return url if n == 1 else f"{base}/{n}"


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    window_start = fetcher.today - timedelta(days=POST_WINDOW_DAYS)
    items = await fetch_pages(
        fetcher,
        lambda n: _page_url(url, n),
        parse_list,
        max_pages=MAX_PAGES,
        keep_going=lambda page: min((i.posted for i in page if i.posted), default=window_start) >= window_start,
    )
    items = [i for i in items if looks_like_event(i.title) and (i.posted is None or i.posted >= window_start)]

    seminars = []
    for item, d in await fetch_details(fetcher, items, lambda i: i.link, parse_detail):
        fallback = title_dates(item.title, item.posted)
        seminars.append(Seminar(
            title=(d.title if d and d.title else item.title),
            link=item.link,
            start=(d.start if d and d.start else fallback[0]),
            end=(d.end if d and d.start else fallback[1]),
            location=(d.location if d else "") or online_hint(item.title),
            organizer=d.organizer if d else "",
            reg_start=d.reg_start if d else None,
            reg_end=d.reg_end if d else None,
            description=d.description if d else "",
        ))
    return seminars
