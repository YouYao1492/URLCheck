"""
DCB (財團法人生物技術開發中心) seminar scraper.
URL: https://www.dcb.org.tw/post_categories/2
"""
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.dcb.org.tw/post_categories/2"
SOURCE_NAME = "DCB"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse DCB seminar page for event information.
    The page contains a table with dates and titles.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Look for table rows or list items containing event info
    # DCB uses a table structure with date and title columns
    table = soup.find("table")
    if table:
        rows = table.find_all("tr")
        for row in rows[1:]:  # Skip header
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

            # Try to extract date and title
            date = extract_date(cell_texts[0]) if cell_texts else ""
            title = cell_texts[1] if len(cell_texts) > 1 else cell_texts[0] if cell_texts else ""

            if title and title != "日期":
                seminars.append(Seminar(
                    title=title,
                    date=date,
                    location="未提供",
                    link=detail_link,
                    source=SOURCE_NAME,
                ))
    else:
        # Fallback: look for list items or divs with event info
        # DCB might use a different structure
        for item in soup.find_all(["li", "div"], class_=lambda c: c and ("post" in c.lower() or "news" in c.lower() or "event" in c.lower())):
            text = clean_text(item.get_text())
            if not text:
                continue

            # Extract date from text
            date = extract_date(text)

            # Find link
            link_tag = item.find("a")
            detail_link = get_absolute_url(url, link_tag.get("href", "")) if link_tag else ""

            # Title is usually the first meaningful text
            title = text
            if len(text) > 100:
                title = text[:100] + "..."

            if title:
                seminars.append(Seminar(
                    title=title,
                    date=date,
                    location="未提供",
                    link=detail_link,
                    source=SOURCE_NAME,
                ))

    print(f"[{SOURCE_NAME}] Found {len(seminars)} seminars")
    return seminars