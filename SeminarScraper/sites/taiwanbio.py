"""
Taiwan BIO (台灣生物產業發展協會) news/seminar scraper.
URL: https://taiwanbio.org.tw/zhtw/news/list
"""
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://taiwanbio.org.tw/zhtw/news/list"
SOURCE_NAME = "Taiwan BIO"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse Taiwan BIO news list page for seminar information.
    Activities are in <li> or <div> elements with dates and titles.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Look for list items or divs that contain news/event entries
    # Taiwan BIO uses <li> elements with date and title
    # Filter out navigation menu items
    items = soup.find_all("li")
    if not items:
        # Fallback to divs
        items = soup.find_all("div", class_=lambda c: c and ("news" in c.lower() or "list" in c.lower() or "item" in c.lower()))

    for item in items:
        text = clean_text(item.get_text())
        if not text or len(text) < 5:
            continue

        # Extract date from text - only keep items with dates
        date = extract_date(text)
        if not date:
            continue

        # Find link
        link_tag = item.find("a")
        detail_link = get_absolute_url(url, link_tag.get("href", "")) if link_tag else ""

        # Skip javascript links
        if "javascript:" in detail_link:
            continue

        # Extract title - usually the link text or first meaningful part
        title = ""
        if link_tag:
            title = clean_text(link_tag.get_text())
        if not title:
            # Try to extract title from text (remove date part)
            title = text
            if date:
                title = text.replace(date, "").strip()
            if len(title) > 100:
                title = title[:100] + "..."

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