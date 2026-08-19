"""
IBMI (生醫產業創新推動方案) seminar scraper.
URL: https://ibmi.taiwan-healthcare.org/
Note: Currently inaccessible - may require login or be discontinued.
"""
from typing import List, Optional

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, extract_date, get_absolute_url, get_soup
from .models import Seminar

URL = "https://ibmi.taiwan-healthcare.org/"
SOURCE_NAME = "IBMI"


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse IBMI page for seminar information.
    Currently inaccessible - returns empty list.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Check if page is accessible and has content
    # Look for any event/seminar related content
    for item in soup.find_all(["li", "div", "article"]):
        text = clean_text(item.get_text())
        if not text or len(text) < 10:
            continue

        date = extract_date(text)
        if not date:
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
        print(f"[{SOURCE_NAME}] No structured activity data found (site may be inaccessible)")

    print(f"[{SOURCE_NAME}] Found {len(seminars)} seminars")
    return seminars