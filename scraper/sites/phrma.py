"""
PhRMA (Pharmaceutical Research and Manufacturers of America) events scraper.
URL: https://phrma.org/events?page=1
"""
import re
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://phrma.org/events?page=1"
SOURCE_NAME = "PhRMA"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse PhRMA events page for seminar information.
    The page contains "Latest Events" with dates and titles.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Remove cookie consent / privacy elements
    for element in soup.select("#your-privacy-choices, .cookie-consent, .privacy-banner, [class*='cookie']"):
        element.decompose()

    # Look for event items - try multiple selectors
    event_items = soup.find_all(["article", "div", "li"], class_=lambda c: c and (
        "event" in c.lower() or "news" in c.lower() or "card" in c.lower()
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

        # Extract title - look for heading or link text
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
            # Fallback: use text without date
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