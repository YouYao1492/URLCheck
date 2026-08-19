"""
ISPE (International Society for Pharmaceutical Engineering) scraper.
URL: https://ispe.org/
"""
import re
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://ispe.org/"
SOURCE_NAME = "ISPE"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse ISPE homepage for conferences, webinars, and training courses.
    The page has multiple sections: Conferences, Webinars, Training Courses.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Remove cookie consent / privacy elements
    for element in soup.select(".cookie-consent, .privacy-banner, [class*='cookie'], [id*='cookie']"):
        element.decompose()

    # Strategy: Look for all links that point to event/conference/webinar pages
    # and extract their surrounding context for dates

    # Find all links that look like events
    event_links = soup.find_all("a", href=True)

    for link in event_links:
        href = link.get("href", "")
        link_text = clean_text(link.get_text())

        # Skip navigation and utility links
        if not link_text or len(link_text) < 5:
            continue
        if "javascript:" in href or "#" in href:
            continue
        if any(word in href.lower() for word in ["login", "signup", "register", "contact", "about", "privacy"]):
            continue

        # Check if this looks like an event link
        is_event = any(word in href.lower() for word in [
            "conference", "webinar", "training", "course", "event", "annual"
        ]) or any(word in link_text.lower() for word in [
            "conference", "webinar", "training", "course", "annual meeting", "expo"
        ])

        if not is_event:
            continue

        # Get parent container for context (date, location)
        parent = link.parent
        context_text = ""
        if parent:
            context_text = clean_text(parent.get_text())

        # Try to find date in context
        date = extract_date(context_text)
        if not date:
            # Try looking at grandparent
            if parent and parent.parent:
                date = extract_date(clean_text(parent.parent.get_text()))

        # Extract title from link text
        title = link_text
        if len(title) > 100:
            title = title[:100] + "..."

        # Extract location from context if available
        location = "未提供"
        # Look for location patterns
        location_match = re.search(r"([A-Z][a-zA-Z\s]+,\s*[A-Z][a-zA-Z\s]+)", context_text)
        if location_match:
            location = clean_text(location_match.group(1))

        seminars.append(Seminar(
            title=title,
            date=date,
            location=location,
            link=get_absolute_url(url, href),
            source=SOURCE_NAME,
        ))

    # Deduplicate by title+link
    seen = set()
    unique_seminars = []
    for s in seminars:
        key = (s.title, s.link)
        if key not in seen:
            seen.add(key)
            unique_seminars.append(s)

    print(f"[{SOURCE_NAME}] Found {len(unique_seminars)} seminars")
    return unique_seminars