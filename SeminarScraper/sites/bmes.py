"""BMES（中華民國生物醫學工程學會）— https://www.bmes.org.tw/seminar.php

列表：每筆是 `div.content1 a[href*=seminar_show.php]`，內含 4 個 span：
      標題（過長會被截成「...」）、「詳細內容」、「會議日期: A - B」、「會議地點:…」。
      依會議日期由新到舊排序，分頁為 ?show_page=N。
詳情：`div.ythmx` 內一組組 <ul><li>標籤：</li><li>值</li></ul>
      （課程名稱／主辦單位／會議日期／會議地點／內容）。報名期限寫在「內容」文字中，常為民國年。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..dates import date_range, extract_registration
from ..htmlutil import absolute_url, block_lines, clean_text, get_soup, summarize
from ..models import Seminar
from .base import Fetcher, SourceError, fetch_details, fetch_pages

MAX_PAGES = 3


@dataclass
class Item:
    title: str
    link: str
    start: date | None = None
    end: date | None = None
    location: str = ""


@dataclass
class Detail:
    title: str = ""
    organizer: str = ""
    start: date | None = None
    end: date | None = None
    location: str = ""
    description: str = ""
    reg_start: date | None = None
    reg_end: date | None = None


def parse_list(html: str, url: str) -> list[Item]:
    soup = get_soup(html)
    if soup.select_one("div.content1") is None:
        raise SourceError("找不到研討會列表區塊 div.content1（網站可能改版）")
    items: list[Item] = []
    for a in soup.select("div.content1 a[href*='seminar_show.php']"):
        spans = [clean_text(s.get_text()) for s in a.find_all("span", recursive=False)]
        if not spans or not spans[0]:
            continue
        date_text = next((s for s in spans if "會議日期" in s), "")
        place_text = next((s for s in spans if "會議地點" in s), "")
        start, end = date_range(date_text)
        items.append(Item(
            title=spans[0],
            link=absolute_url(url, a["href"]),
            start=start, end=end,
            location=place_text.split(":", 1)[-1].split("：", 1)[-1].strip() if place_text else "",
        ))
    return items


def parse_detail(html: str, url: str) -> Detail:
    box = get_soup(html).select_one("div.ythmx")
    if box is None:
        raise SourceError("找不到詳情欄位 div.ythmx（網站可能改版）")
    fields = {}
    for ul in box.find_all("ul", recursive=False):
        cells = ul.find_all("li", recursive=False)
        if len(cells) >= 2:
            fields[clean_text(cells[0].get_text()).rstrip("：: ")] = cells[1]

    def text(name: str) -> str:
        return clean_text(fields[name].get_text()) if name in fields else ""

    start, end = date_range(text("會議日期"))
    lines = block_lines(fields["內容"]) if "內容" in fields else []
    reg_start, reg_end = extract_registration(" ".join(lines))
    title = text("課程名稱")
    return Detail(
        title=title, organizer=text("主辦單位"), start=start, end=end,
        location=text("會議地點"),
        description=summarize(lines, drop=(title,)),
        reg_start=reg_start, reg_end=reg_end,
    )


def _in_range(item: Item, cutoff: date) -> bool:
    last = item.end or item.start
    return last is None or last >= cutoff


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    base = url.split("?")[0]
    items = await fetch_pages(
        fetcher,
        lambda n: url if n == 1 else f"{base}?show_page={n}",
        parse_list,
        max_pages=MAX_PAGES,
        # 列表依日期由新到舊：這一頁最舊的活動仍未過期，下一頁才可能還有未過期的
        keep_going=lambda page: min((i.start for i in page if i.start), default=fetcher.cutoff) >= fetcher.cutoff,
    )
    items = [i for i in items if _in_range(i, fetcher.cutoff)]
    seen: set[str] = set()
    items = [i for i in items if not (i.link in seen or seen.add(i.link))]

    seminars = []
    for item, d in await fetch_details(fetcher, items, lambda i: i.link, parse_detail):
        seminars.append(Seminar(
            title=(d.title if d and d.title else item.title),
            link=item.link,
            start=(d.start if d and d.start else item.start),
            end=(d.end if d and d.start else item.end),
            location=(d.location if d and d.location else item.location),
            organizer=d.organizer if d else "",
            reg_start=d.reg_start if d else None,
            reg_end=d.reg_end if d else None,
            description=d.description if d else "",
        ))
    return seminars
