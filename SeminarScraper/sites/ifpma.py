"""
IFPMA (International Federation of Pharmaceutical Manufacturers & Associations) scraper.
URL: https://www.ifpma.org/past-events/
Note: Only shows past events. Low priority.
"""
import re
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.ifpma.org/past-events/"
SOURCE_NAME = "IFPMA"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse IFPMA past events page.
    The page shows historical events with year filters.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Look for event items
    event_items = soup.find_all(["article", "div", "li"], class_=lambda c: c and (
        "event" in c.lower() or "post" in c.lower() or "item" in c.lower()
    ))

    if not event_items:
        # Fallback: look for any elements with date-like text
        for item in soup.find_all(["div", "li"]):
            text = clean_text(item.get_text())
            if extract_date(text) and len(text) > 10:
                event_items.append(item)

    for item in event_items:
        text = clean_text(item.get_text())
        if not text or len(text) < 10:
            continue

        # Extract date
        date = extract_date(text)
        if not date:
            continue

        # Extract title
        title = ""
        for tag in ["h2", "h3", "h4", "h5", "strong"]:
            title_tag = item.find(tag)
            if title_tag:
                title = clean_text(title_tag.get_text())
                break

        if not title:
            # Try link text
            link_tag = item.find("a")
            if link_tag:
                title = clean_text(link_tag.get_text())

        if not title:
            title = text.replace(date, "").strip()
            if len(title) > 100:
                title = title[:100] + "..."

        # Extract link
        link = ""
        link_tag = item.find("a", href=True)
        if link_tag:
            href = link_tag.get("href", "")
            if href and "javascript:" not in href:
                link = get_absolute_url(url, href)

        if title:
            seminars.append(Seminar(
                title=title,
                date=date,
                location="未提供",
                link=link,
                source=SOURCE_NAME,
            ))

    # Deduplicate by title+date
    seen = set()
    unique_seminars = []
    for s in seminars:
        key = (s.title, s.date)
        if key not in seen:
            seen.add(key)
            unique_seminars.append(s)

    print(f"[{SOURCE_NAME}] Found {len(unique_seminars)} seminars")
    return unique_seminars