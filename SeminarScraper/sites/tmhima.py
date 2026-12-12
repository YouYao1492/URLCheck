"""TMHIMA — https://www.tmhima.org.tw/publicUI/D/D102.aspx

活動列表使用 ASP.NET __doPostBack：要對每個活動 POST 一次才能拿到含「活動場次」的詳情頁，
從中取得實際活動日期與地點。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date

from ..dates import extract_registration, first_date
from ..htmlutil import absolute_url, clean_text, get_soup
from ..models import Seminar
from .base import Fetcher, SourceError

log = logging.getLogger(__name__)


@dataclass
class ListPage:
    fields: dict[str, str]
    entries: list[tuple[str, str]] = field(default_factory=list)   # (活動名稱, __doPostBack 目標)


@dataclass
class Detail:
    start: date | None = None
    location: str = ""
    link: str = ""
    reg_start: date | None = None
    reg_end: date | None = None
    description: str = ""


def parse_list(html: str) -> ListPage:
    soup = get_soup(html)
    viewstate = soup.find("input", {"id": "__VIEWSTATE"})
    validation = soup.find("input", {"id": "__EVENTVALIDATION"})
    generator = soup.find("input", {"id": "__VIEWSTATEGENERATOR"})
    if not viewstate or not validation:
        raise SourceError("缺少 ASP.NET 表單欄位 __VIEWSTATE / __EVENTVALIDATION（網站可能改版）")

    table = soup.find("table", id=lambda x: x and "GridView1" in x)
    if not table:
        raise SourceError("找不到活動表格 GridView1（網站可能改版）")

    page = ListPage(fields={
        "__VIEWSTATE": viewstate.get("value", ""),
        "__EVENTVALIDATION": validation.get("value", ""),
        "__VIEWSTATEGENERATOR": generator.get("value", "") if generator else "",
    })
    # 不限定 class="row"：交錯列的 class 可能不同；沒有活動連結的列（表頭等）會自然被略過
    for tr in table.find_all("tr"):
        a = tr.find("a", id=lambda x: x and "link_actname" in x)
        if not a:
            continue
        title = clean_text(a.get_text())
        m = re.search(r"__doPostBack\('([^']+)'", a.get("href", ""))
        if not m:
            log.warning("[TMHIMA] 略過非 postback 連結：%s", title)
            continue
        page.entries.append((title, m.group(1)))
    return page


def parse_detail(html: str, base_url: str) -> Detail:
    """活動場次表欄位：天數 | 日期 | 地點 | 區域 | 積分 | 人數限制 | 積分類別（取第一個場次）。"""
    soup = get_soup(html)
    detail = Detail()

    form = soup.find("form")
    if form and form.get("action"):
        detail.link = absolute_url(base_url, form["action"])

    for table in soup.find_all("table"):
        header = table.get_text(strip=True)
        if not ("天數" in header and "日期" in header and "地點" in header):
            continue
        for row in table.find_all("tr")[1:]:
            cells = row.find_all("td")
            if len(cells) < 3:
                continue
            d = first_date(clean_text(cells[1].get_text()))
            loc = clean_text(cells[2].get_text())
            if loc and loc != "地點":
                detail.location = loc
            if d:
                detail.start = d
                break
        if detail.start:
            break

    page_text = clean_text(soup.get_text())
    if not detail.start:
        detail.start = first_date(page_text)
    detail.reg_start, detail.reg_end = extract_registration(page_text)

    meta = soup.find("meta", attrs={"name": "description"})
    if meta and meta.get("content"):
        detail.description = clean_text(meta["content"])[:200]
    return detail


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    page = parse_list(await fetcher.get_html(url))

    seminars: list[Seminar] = []
    failures = 0
    for title, target in page.entries:
        try:
            html = await fetcher.post_form(url, {
                "__EVENTTARGET": target, "__EVENTARGUMENT": "", **page.fields,
            })
        except SourceError as exc:
            failures += 1
            log.warning("[TMHIMA] 讀取詳情頁失敗（保留標題）：%s — %s", title, exc)
            seminars.append(Seminar(title=title, link=url))
            continue
        d = parse_detail(html, url)
        seminars.append(Seminar(
            title=title, start=d.start, location=d.location,
            link=d.link or url,
            reg_start=d.reg_start, reg_end=d.reg_end, description=d.description,
        ))

    if page.entries and failures == len(page.entries):
        raise SourceError("所有活動的詳情頁都讀取失敗")
    return seminars
