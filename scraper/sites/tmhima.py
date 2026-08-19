"""
TMHIMA (台灣健康資訊管理學會) seminar scraper.
URL: https://www.tmhima.org.tw/publicUI/D/D102.aspx
Note: This page currently only shows contact info, no activity list.
"""
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.tmhima.org.tw/publicUI/D/D102.aspx"
SOURCE_NAME = "TMHIMA"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse TMHIMA page for seminar information.
    Currently the page only shows contact info without structured activity data.
    Returns empty list if no structured data found.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Look for any table or list with event-like content
    # Check for tables
    tables = soup.find_all("table")
    for table in tables:
        rows = table.find_all("tr")
        for row in rows:
            cells = row.find_all("td")
            if len(cells) < 2:
                continue

            cell_texts = [clean_text(cell.get_text()) for cell in cells]
            combined_text = " ".join(cell_texts)

            # Check if this looks like an event entry (has date and title)
            date = extract_date(combined_text)
            if not date:
                continue

            # Find link
            link_tag = row.find("a")
            detail_link = get_absolute_url(url, link_tag.get("href", "")) if link_tag else ""

            # Determine title
            title = cell_texts[1] if len(cell_texts) > 1 else cell_texts[0]

            seminars.append(Seminar(
                title=title,
                date=date,
                location="未提供",
                link=detail_link,
                source=SOURCE_NAME,
            ))

    # Also check for list items with dates
    if not seminars:
        for item in soup.find_all(["li", "div"]):
            text = clean_text(item.get_text())
            date = extract_date(text)
            if not date or len(text) < 10:
                continue

            link_tag = item.find("a")
            detail_link = get_absolute_url(url, link_tag.get("href", "")) if link_tag else ""

            title = text
            if len(title) > 100:
                title = title[:100] + "..."

            seminars.append(Seminar(
                title=title,
                date=date,
                location="未提供",
                link=detail_link,
                source=SOURCE_NAME,
            ))

    if not seminars:
        print(f"[{SOURCE_NAME}] No structured activity data found on page")

    print(f"[{SOURCE_NAME}] Found {len(seminars)} seminars")
    return seminars