"""TCHE（台灣臨床研究倫理學會）— https://www.tche.org.tw/newUI/D1/D10001.aspx

表格欄位：活動日期 | 活動名稱 | 地點 | 詳細 | 報名
"""
from __future__ import annotations

from ..dates import date_range, extract_registration
from ..htmlutil import absolute_url, clean_text, get_soup
from ..models import Seminar
from .base import Fetcher, SourceError


def parse(html: str, url: str) -> list[Seminar]:
    table = get_soup(html).find("table")
    if not table:
        raise SourceError("找不到活動表格（網站可能改版）")

    seminars: list[Seminar] = []
    for row in table.find_all("tr")[1:]:
        cells = row.find_all("td")
        if len(cells) < 3:
            continue
        texts = [clean_text(c.get_text()) for c in cells]

        detail_link = register_link = ""
        for a in row.find_all("a"):
            href = a.get("href", "")
            label = clean_text(a.get_text())
            if "報名" in label or "register" in href.lower():
                register_link = absolute_url(url, href)
            elif "詳細" in label or "detail" in href.lower() or "view" in href.lower():
                detail_link = absolute_url(url, href)

        title = texts[1]
        if not title:
            continue
        start, end = date_range(texts[0])
        reg_start, reg_end = extract_registration(" ".join(texts))
        seminars.append(Seminar(
            title=title,
            start=start, end=end,
            location="" if texts[2].isdigit() else texts[2],
            reg_start=reg_start, reg_end=reg_end,
            link=detail_link or register_link,
        ))
    return seminars


async def scrape(fetcher: Fetcher, url: str) -> list[Seminar]:
    return parse(await fetcher.get_html(url), url)
