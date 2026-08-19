"""
DIA Webinar scraper.
URL: https://www.diaglobal.org/en/course-listing/webinar/listing
"""
import re
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.diaglobal.org/en/course-listing/webinar/listing"
SOURCE_NAME = "DIA Webinar"


def _parse_date(text: str) -> str:
    """
    Parse date from text. Supports formats like:
    - "Sep 09, 2026"
    - "September 9, 2026"
    - "2026-09-09"
    """
    if not text:
        return ""

    # Try YYYY-MM-DD format first
    match = re.search(r"(20\d{2})[-/](\d{1,2})[-/](\d{1,2})", text)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"

    # Try "Sep 09, 2026" or "September 9, 2026"
    months = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04",
        "may": "05", "jun": "06", "jul": "07", "aug": "08",
        "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    }

    date_pattern = r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s*(\d{4})"
    match = re.search(date_pattern, text)
    if match:
        month_str = match.group(1)[:3].lower()
        month = months.get(month_str, "01")
        return f"{match.group(3)}-{month}-{int(match.group(2)):02d}"

    return ""


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse DIA Webinar listing page.
    The page shows categories of webinars. May need to follow links to sub-pages.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Look for webinar entries - try multiple selectors
    webinar_items = soup.find_all(["article", "div", "li"], class_=lambda c: c and (
        "webinar" in c.lower() or "course" in c.lower() or "event" in c.lower()
    ))

    if not webinar_items:
        # Fallback: look for any elements with date-like text
        for item in soup.find_all(["div", "li"]):
            text = clean_text(item.get_text())
            if _parse_date(text) and len(text) > 10:
                webinar_items.append(item)

    for item in webinar_items:
        text = clean_text(item.get_text())
        if not text or len(text) < 10:
            continue

        # Extract date
        date = _parse_date(text)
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
                location="線上",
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