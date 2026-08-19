"""
TCHE (台灣臨床研究倫理學會) seminar scraper.
URL: https://www.tche.org.tw/newUI/D1/D10001.aspx
"""
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.tche.org.tw/newUI/D1/D10001.aspx"
SOURCE_NAME = "TCHE"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse TCHE seminar page for event information.
    The page contains a table with: 活動日期, 活動名稱, 地點, 詳細, 報名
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

    # Find header row to understand column structure
    rows = table.find_all("tr")
    if not rows:
        return []

    # Skip header row (first row)
    for row in rows[1:]:
        cells = row.find_all("td")
        if len(cells) < 3:
            continue

        # Extract cell texts
        cell_texts = [clean_text(cell.get_text()) for cell in cells]

        # Find links in this row
        links = row.find_all("a")
        detail_link = ""
        register_link = ""

        for link in links:
            href = link.get("href", "")
            link_text = clean_text(link.get_text())

            if "報名" in link_text or "register" in href.lower():
                register_link = get_absolute_url(url, href)
            elif "詳細" in link_text or "detail" in href.lower() or "view" in href.lower():
                detail_link = get_absolute_url(url, href)

        # If no register link found, use detail link
        if not register_link and detail_link:
            register_link = detail_link

        # Determine fields based on column count
        # Typical layout: 活動日期 | 活動名稱 | 地點 | 詳細 | 報名
        if len(cell_texts) >= 3:
            date = extract_date(cell_texts[0]) if cell_texts else ""
            title = cell_texts[1] if len(cell_texts) > 1 else ""
            # Location is usually the 3rd column, but skip if it's just a number
            location = cell_texts[2] if len(cell_texts) > 2 and not cell_texts[2].isdigit() else "未提供"

            if title:
                seminars.append(Seminar(
                    title=title,
                    date=date,
                    location=location,
                    link=register_link or detail_link,
                    source=SOURCE_NAME,
                ))

    print(f"[{SOURCE_NAME}] Found {len(seminars)} seminars")
    return seminars