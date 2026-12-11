"""
DIA Global Events scraper.
URL: https://www.diaglobal.org/en/general/global-events
"""
import re
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.diaglobal.org/en/general/global-events"
SOURCE_NAME = "DIA Global"


def _parse_date_range(text: str) -> str:
    """
    Parse date range like "Sep 09, 2026 - Sep 11, 2026" to "2026-09-09~2026-09-11".
    Also handles single dates like "Sep 09, 2026" -> "2026-09-09".
    """
    if not text:
        return ""

    months = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04",
        "may": "05", "jun": "06", "jul": "07", "aug": "08",
        "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    }

    # Find all date patterns like "Sep 09, 2026"
    date_pattern = r"([A-Za-z]{3})\s+(\d{1,2}),\s*(\d{4})"
    dates = re.findall(date_pattern, text)

    if not dates:
        return ""

    normalized = []
    for month_str, day, year in dates:
        month = months.get(month_str.lower(), "01")
        normalized.append(f"{year}-{month}-{int(day):02d}")

    if len(normalized) == 1:
        return normalized[0]
    elif len(normalized) >= 2:
        return f"{normalized[0]}~{normalized[-1]}"

    return ""


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse DIA Global Events page for seminar information.
    The page contains event blocks with date, location, title, and registration link.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Look for event blocks - try multiple selectors
    # Common patterns: div with event class, article, or specific event containers
    event_blocks = soup.find_all(["div", "article"], class_=lambda c: c and (
        "event" in c.lower() or "card" in c.lower() or "item" in c.lower()
    ))

    if not event_blocks:
        # Fallback: look for any divs that contain date-like text
        for div in soup.find_all("div"):
            text = clean_text(div.get_text())
            if "20" in text and re.search(r"[A-Za-z]{3}\s+\d{1,2},?\s*\d{4}", text):
                event_blocks.append(div)

    for block in event_blocks:
        text = clean_text(block.get_text())
        if not text or len(text) < 10:
            continue

        # Extract date
        date = _parse_date_range(text)
        if not date:
            continue

        # Extract title - look for h2, h3, h4, or strong elements
        title = ""
        for tag in ["h2", "h3", "h4", "h5", "strong"]:
            title_tag = block.find(tag)
            if title_tag:
                title = clean_text(title_tag.get_text())
                break

        if not title:
            # Try to extract title from text (remove date and location)
            title = text
            # Remove date patterns
            title = re.sub(r"[A-Za-z]{3}\s+\d{1,2},?\s*\d{4}", "", title)
            title = re.sub(r"[-~]", " ", title)
            title = clean_text(title)
            if len(title) > 100:
                title = title[:100] + "..."

        # Extract location
        location = "未提供"
        # Look for location patterns like "City, Country"
        location_match = re.search(r"([A-Z][a-zA-Z\s]+,\s*[A-Z][a-zA-Z\s]+)", text)
        if location_match:
            location = clean_text(location_match.group(1))

        # Extract link
        link = ""
        link_tag = block.find("a", href=True)
        if link_tag:
            href = link_tag.get("href", "")
            if href and "javascript:" not in href:
                link = get_absolute_url(url, href)

        if title:
            seminars.append(Seminar(
                title=title,
                date=date,
                location=location,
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