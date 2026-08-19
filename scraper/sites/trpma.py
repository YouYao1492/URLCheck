"""
TRPMA (台灣研發型生技新藥發展協會) seminar scraper.
URL: https://trpma.org.tw/cmn/events
"""
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://trpma.org.tw/cmn/events"
SOURCE_NAME = "TRPMA"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse TRPMA events page for seminar information.
    The page contains an HTML table with: 日期, 名稱, 主辦單位, 地點
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Find the main table
    table = soup.find("table")
    if not table:
        print(f"[{SOURCE_NAME}] No table found on page")
        return []

    rows = table.find_all("tr")
    if not rows:
        return []

    # Skip header row
    for row in rows[1:]:
        cells = row.find_all("td")
        if len(cells) < 2:
            continue

        cell_texts = [clean_text(cell.get_text()) for cell in cells]

        # Find links in this row
        links = row.find_all("a")
        detail_link = ""
        for link in links:
            href = link.get("href", "")
            if href:
                detail_link = get_absolute_url(url, href)
                break

        # Typical layout: 日期 | 名稱 | 主辦單位 | 地點
        date = extract_date(cell_texts[0]) if cell_texts else ""
        title = cell_texts[1] if len(cell_texts) > 1 else ""
        location = cell_texts[3] if len(cell_texts) > 3 else "未提供"

        if title:
            seminars.append(Seminar(
                title=title,
                date=date,
                location=location,
                link=detail_link,
                source=SOURCE_NAME,
            ))

    print(f"[{SOURCE_NAME}] Found {len(seminars)} seminars")
    return seminars