"""TCHE（社團法人台灣醫務管理學會）活動公告及線上報名 — https://www.tche.org.tw/newUI/D1/D10001.aspx

列表：`table#cntPlaceHolder_GridView1`，欄位為
      活動日期 | 活動名稱 | 天數 | 主辦單位 | 活動地點 | 活動詳情（連結到 D100011.aspx?actid=…）| 報名名單 | 我要報名 …
      只列出目前開放的活動，沒有分頁。
詳情：活動簡介（`活動簡介：` 之後的內容）與「活動日期」表（各場次日期與「網路報名截止日期」）。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from ..dates import find_dates, first_date
from ..htmlutil import absolute_url, block_lines, cell_text, clean_text, get_soup, summarize, table_columns
from ..models import Seminar
from .base import Fetcher, SourceError, fetch_details


@dataclass
class Item:
    title: str
    link: str
    start: date | None = None
    end: date | None = None
    organizer: str = ""
    location: str = ""


@dataclass
class Detail:
    start: date | None = None
    end: date | None = None
    location: str = ""
    organizer: str = ""
    description: str = ""
    reg_end: date | None = None


def parse_list(html: str, url: str) -> list[Item]:
    table = get_soup(html).select_one("table#cntPlaceHolder_GridView1")
    if table is None:
        raise SourceError("找不到活動表格 cntPlaceHolder_GridView1（網站可能改版）")
    col = table_columns(table)
    need = ("活動日期", "活動名稱")
    if not all(k in col for k in need):
        raise SourceError(f"活動表格欄位與預期不符：{list(col)}")

    def cell(cells, name: str) -> str:
        return cell_text(cells, col, name)

    items = []
    for tr in table.find_all("tr")[1:]:
        cells = tr.find_all("td")
        if len(cells) < 2:
            continue
        title = cell(cells, "活動名稱")
        if not title:
            continue
        a = tr.select_one("a[href*='D100011']")
        if a is None and "活動詳情" in col and col["活動詳情"] < len(cells):
            a = cells[col["活動詳情"]].find("a", href=True)
        start = first_date(cell(cells, "活動日期"))
        days = cell(cells, "天數")
        end = start + timedelta(days=int(days) - 1) if start and days.isdigit() and int(days) > 1 else None
        items.append(Item(
            title=title,
            link=absolute_url(url, a["href"]) if a else url,
            start=start, end=end,
            organizer=cell(cells, "主辦單位"), location=cell(cells, "活動地點"),
        ))
    return items


def parse_detail(html: str, url: str) -> Detail:
    soup = get_soup(html)
    if soup.select_one("#cntPlaceHolder_lbl_actdesc") is None:
        raise SourceError("找不到活動名稱欄位 lbl_actdesc（網站可能改版）")

    def span(suffix: str) -> str:
        tag = soup.select_one(f"#cntPlaceHolder_lbl_{suffix}")
        return clean_text(tag.get_text()) if tag else ""

    description = ""
    label = next((l for l in soup.find_all("label") if clean_text(l.get_text()).startswith("活動簡介")), None)
    if label is not None and label.parent is not None:
        lines = [l for l in block_lines(label.parent) if not l.startswith("活動簡介")]
        description = summarize(lines, drop=(span("actdesc"),))

    detail = Detail(location=span("actplace"), organizer=span("sponsor"), description=description)

    table = soup.select_one("table#cntPlaceHolder_gv_date")
    if table is not None:
        col = table_columns(table)
        dates, deadlines = [], []
        for tr in table.find_all("tr")[1:]:
            cells = tr.find_all("td")
            if len(cells) <= max(col.get("活動日期", 0), col.get("網路報名截止日期", 0)):
                continue
            d = first_date(cells[col["活動日期"]].get_text()) if "活動日期" in col else None
            r = first_date(cells[col["網路報名截止日期"]].get_text()) if "網路報名截止日期" in col else None
            if d:
                dates.append(d)
            if r:
                deadlines.append(r)
        if dates:
            detail.start = min(dates)
            detail.end = max(dates) if max(dates) != min(dates) else None
        if deadlines:
            detail.reg_end = max(deadlines)       # 多個場次時，取最後一個報名截止日
    return detail


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    items = [i for i in parse_list(await fetcher.get_html(url), url)
             if (i.end or i.start) is None or (i.end or i.start) >= fetcher.cutoff]

    seminars = []
    for item, d in await fetch_details(fetcher, items, lambda i: i.link, parse_detail):
        seminars.append(Seminar(
            title=item.title, link=item.link,
            start=(d.start if d and d.start else item.start),
            end=(d.end if d and d.start else item.end),
            location=(d.location if d and d.location else item.location),
            organizer=(d.organizer if d and d.organizer else item.organizer),
            reg_end=d.reg_end if d else None,
            description=d.description if d else "",
        ))
    return seminars
