"""TRPMA（台灣研發型生技新藥發展協會）活動資訊 — https://trpma.org.tw/cmn/events

列表：`table.table-striped` 的每一列是「日期 | 活動名稱（連結到 /cmn/events/event_N）| 主辦單位 | 地點」，
      依活動日期由新到舊，分頁為 ?page=N。日期文字中間夾有零寬空白字元（`2026/​12/04`），解析前會先移除。
詳情：側欄 `div.widget-text` 有「主辦單位／時間／地點／聯絡人」；`#event-about` 是活動介紹全文。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from ..dates import date_range, extract_registration, first_date
from ..htmlutil import absolute_url, block_lines, cell_text, clean_text, get_soup, summarize, table_columns
from ..models import Seminar
from .base import Fetcher, SourceError, fetch_details, fetch_pages

MAX_PAGES = 3


@dataclass
class Item:
    title: str
    link: str
    start: date | None
    organizer: str = ""
    location: str = ""


@dataclass
class Detail:
    start: date | None = None
    end: date | None = None
    organizer: str = ""
    location: str = ""
    description: str = ""
    reg_start: date | None = None
    reg_end: date | None = None


def parse_list(html: str, url: str) -> list[Item]:
    table = get_soup(html).select_one("table.table-striped")
    if table is None:
        raise SourceError("找不到活動表格 table.table-striped（網站可能改版）")
    col = table_columns(table)
    if "日期" not in col or "活動名稱" not in col:
        raise SourceError(f"活動表格欄位與預期不符：{list(col)}（網站可能改版）")

    items = []
    for tr in table.find_all("tr"):
        cells = tr.find_all("td")
        if not cells:
            continue                      # 表頭（th）列
        ti = col["活動名稱"]
        a = cells[ti].find("a", href=True) if ti < len(cells) else None
        title = cell_text(cells, col, "活動名稱")
        if not title:
            continue
        items.append(Item(
            title=title,
            link=absolute_url(url, a["href"]) if a else url,
            start=first_date(cell_text(cells, col, "日期")),
            organizer=cell_text(cells, col, "主辦單位"),
            location=cell_text(cells, col, "地點"),
        ))
    return items


def parse_detail(html: str, url: str) -> Detail:
    soup = get_soup(html)
    about = soup.select_one("#event-about")
    if about is None:
        raise SourceError("找不到活動介紹區塊 #event-about（網站可能改版）")

    side: dict[str, str] = {}
    for b in soup.select("div.widget-text b"):
        ul = b.find_next_sibling("ul")
        if ul is not None:
            side[clean_text(b.get_text())] = " ".join(clean_text(li.get_text()) for li in ul.find_all("li"))

    lines = block_lines(about)
    start, end = date_range(side.get("時間", ""))
    reg_start, reg_end = extract_registration(" ".join(lines))
    title_tag = soup.find("h5")
    title = clean_text(title_tag.get_text()) if title_tag else ""
    return Detail(
        start=start, end=end, organizer=side.get("主辦單位", ""), location=side.get("地點", ""),
        description=summarize(lines, drop=(title,)), reg_start=reg_start, reg_end=reg_end,
    )


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    base = url.split("?")[0]
    items = await fetch_pages(
        fetcher,
        lambda n: url if n == 1 else f"{base}?page={n}",
        parse_list,
        max_pages=MAX_PAGES,
        keep_going=lambda page: min((i.start for i in page if i.start), default=fetcher.cutoff) >= fetcher.cutoff,
    )
    seen: set[str] = set()
    items = [i for i in items
             if (i.start is None or i.start >= fetcher.cutoff) and not (i.link in seen or seen.add(i.link))]

    seminars = []
    for item, d in await fetch_details(fetcher, items, lambda i: i.link, parse_detail):
        seminars.append(Seminar(
            title=item.title, link=item.link,
            start=item.start or (d.start if d else None),
            end=d.end if d and (d.start == item.start or item.start is None) else None,
            organizer=item.organizer or (d.organizer if d else ""),
            location=item.location or (d.location if d else ""),
            reg_start=d.reg_start if d else None,
            reg_end=d.reg_end if d else None,
            description=d.description if d else "",
        ))
    return seminars
