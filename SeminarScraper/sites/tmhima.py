"""TMHIMA（社團法人台灣病歷資訊管理學會）活動資訊 — https://www.tmhima.org.tw/publicUI/D/D102.aspx

列表：ASP.NET GridView（`table[id$=GridView1]`），欄位 活動名稱 | 報名開始 | 報名截止 | 報名作業；
      列的 class 交替為 row1 / alt。活動名稱是 `__doPostBack` 連結（id 含 link_actname），沒有實際網址。
詳情：必須對列表頁 POST 該連結的 __EVENTTARGET（連同表單所有隱藏欄位）才會得到詳情頁，
      其中有 lbl_actname / lbl_sdate / lbl_edate / lbl_companyM / lbl_actdesc，
      以及「活動場次」表（天數 | 日期 | 地點 | …）。詳情頁表單的 action 是該活動專屬網址，用作詳情連結。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date

from ..dates import extract_registration, first_date
from ..htmlutil import absolute_url, block_lines, cell_text, clean_text, get_soup, summarize, table_columns
from ..models import Seminar
from .base import Fetcher, SourceError

log = logging.getLogger(__name__)

_NOTICE = re.compile(r"^(?:會員|報名)?注意事項")


@dataclass
class Entry:
    title: str
    target: str
    reg_start: date | None = None
    reg_end: date | None = None


@dataclass
class ListPage:
    fields: dict[str, str]
    entries: list[Entry] = field(default_factory=list)


@dataclass
class Detail:
    title: str = ""
    start: date | None = None
    end: date | None = None
    location: str = ""
    organizer: str = ""
    link: str = ""
    reg_start: date | None = None
    reg_end: date | None = None
    description: str = ""


def _grid(soup):
    return soup.find("table", id=re.compile(r"GridView1$"))


def parse_list(html: str) -> ListPage:
    soup = get_soup(html)
    form = soup.find("form")
    if form is None or soup.find("input", {"name": "__VIEWSTATE"}) is None:
        raise SourceError("缺少 ASP.NET 表單欄位 __VIEWSTATE（網站可能改版）")
    table = _grid(soup)
    if table is None:
        raise SourceError("找不到活動表格 GridView1（網站可能改版）")

    # 瀏覽器送出表單時會帶上所有 hidden 欄位，這裡一併帶上
    fields = {i["name"]: i.get("value", "") for i in form.find_all("input", {"type": "hidden"}) if i.get("name")}

    col = table_columns(table)

    page = ListPage(fields=fields)
    for tr in table.find_all("tr"):
        a = tr.find("a", id=re.compile(r"link_actname$"))
        if a is None:
            continue
        m = re.search(r"__doPostBack\('([^']+)'", a.get("href", ""))
        if not m:
            log.warning("[TMHIMA] 略過非 postback 連結：%s", clean_text(a.get_text()))
            continue
        cells = tr.find_all("td")

        def date_at(name: str) -> date | None:
            i = col.get(name)
            return first_date(cells[i].get_text()) if i is not None and i < len(cells) else None

        page.entries.append(Entry(clean_text(a.get_text()), m.group(1), date_at("報名開始"), date_at("報名截止")))
    return page


def parse_detail(html: str, base_url: str) -> Detail:
    soup = get_soup(html)
    name = soup.select_one("[id$=lbl_actname]")
    if name is None:
        raise SourceError("找不到活動名稱欄位 lbl_actname（網站可能改版）")

    def text(suffix: str) -> str:
        tag = soup.select_one(f"[id$=lbl_{suffix}]")
        return clean_text(tag.get_text()) if tag else ""

    detail = Detail(
        title=clean_text(name.get_text()),
        organizer=text("companyM"),
        reg_start=first_date(text("sdate")),
        reg_end=first_date(text("edate")),
    )
    form = soup.find("form")
    if form is not None and form.get("action"):
        detail.link = absolute_url(base_url, form["action"])

    desc_tag = soup.select_one("[id$=lbl_actdesc]")
    if desc_tag is not None:
        lines = block_lines(desc_tag)
        cut = next((i for i, l in enumerate(lines) if _NOTICE.match(l)), len(lines))   # 後面是會員／報名注意事項，不是活動介紹
        detail.description = summarize(lines[:cut], drop=(detail.title,))
    if not detail.reg_start and not detail.reg_end:
        detail.reg_start, detail.reg_end = extract_registration(clean_text(soup.get_text()))

    table = _grid(soup)
    if table is not None:
        col = table_columns(table)
        dates, places = [], []
        for tr in table.find_all("tr")[1:]:
            cells = tr.find_all("td")
            di, pi = col.get("日期"), col.get("地點")
            d = first_date(cells[di].get_text()) if di is not None and di < len(cells) else None
            p = clean_text(cells[pi].get_text()) if pi is not None and pi < len(cells) else ""
            if d:
                dates.append(d)
            if p and p not in places:
                places.append(p)
        if dates:
            detail.start = min(dates)
            detail.end = max(dates) if max(dates) != min(dates) else None
        detail.location = "、".join(places[:3])
    return detail


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    page = parse_list(await fetcher.get_html(url))

    seminars: list[Seminar] = []
    failures = 0
    for entry in page.entries:
        try:
            d = parse_detail(await fetcher.post_form(url, {
                **page.fields, "__EVENTTARGET": entry.target, "__EVENTARGUMENT": "",
            }), url)
        except SourceError as exc:
            failures += 1
            log.warning("[TMHIMA] 讀取詳情頁失敗（保留列表資訊）：%s — %s", entry.title, exc)
            seminars.append(Seminar(title=entry.title, link=url, reg_start=entry.reg_start, reg_end=entry.reg_end))
            continue
        seminars.append(Seminar(
            title=d.title or entry.title, link=d.link or url,
            start=d.start, end=d.end, location=d.location, organizer=d.organizer,
            reg_start=d.reg_start or entry.reg_start, reg_end=d.reg_end or entry.reg_end,
            description=d.description,
        ))

    if page.entries and failures == len(page.entries):
        raise SourceError("所有活動的詳情頁都讀取失敗")
    return seminars
