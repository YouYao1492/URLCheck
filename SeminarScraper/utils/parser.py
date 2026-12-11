"""
Shared HTML parsing utilities.
"""
import re
from typing import List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup


def get_soup(html: str) -> BeautifulSoup:
    """Parse HTML string into BeautifulSoup object."""
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        # Fallback to built-in parser if lxml is not available
        return BeautifulSoup(html, "html.parser")


def extract_date(text: str) -> str:
    """
    Extract date from text in various formats and normalize to YYYY-MM-DD.
    Supports formats like:
    - 2026/08/13
    - 2026-08-13
    - 2026.08.13
    - 2026年8月13日
    - 8/13/2026
    """
    if not text:
        return ""

    # Try various date patterns
    patterns = [
        # YYYY/MM/DD or YYYY-MM-DD or YYYY.MM.DD
        r"(20\d{2})[/\-.](\d{1,2})[/\-.](\d{1,2})",
        # YYYY年M月D日
        r"(20\d{2})年(\d{1,2})月(\d{1,2})日",
        # M/D/YYYY
        r"(\d{1,2})/(\d{1,2})/(20\d{2})",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            groups = match.groups()
            if len(groups) == 3:
                # Check if first group is year (4 digits)
                if len(groups[0]) == 4:
                    year, month, day = groups
                else:
                    month, day, year = groups
                return f"{year}-{int(month):02d}-{int(day):02d}"

    return ""


def extract_date_range(text: str) -> str:
    """
    Extract date range from text and return as "YYYY-MM-DD ~ YYYY-MM-DD" or single date.
    """
    if not text:
        return ""

    # Find all dates in the text
    dates = re.findall(r"(20\d{2})[/\-.](\d{1,2})[/\-.](\d{1,2})", text)
    if not dates:
        dates = re.findall(r"(20\d{2})年(\d{1,2})月(\d{1,2})日", text)

    if not dates:
        return extract_date(text)

    normalized = [f"{y}-{int(m):02d}-{int(d):02d}" for y, m, d in dates]
    if len(normalized) == 1:
        return normalized[0]
    elif len(normalized) >= 2:
        return f"{normalized[0]} ~ {normalized[-1]}"

    return ""


def parse_date_tw(date_str: str) -> str:
    """Parse Taiwan date format to YYYY-MM-DD."""
    if not date_str:
        return "未提供"

    # Handle 2026/08/28 format
    match = re.match(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})", date_str)
    if match:
        year, month, day = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"

    # Handle 2026年8月28日 format
    match = re.match(r"(\d{4})年(\d{1,2})月(\d{1,2})日", date_str)
    if match:
        year, month, day = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"

    return date_str  # Return original if can't parse


def clean_text(text: str) -> str:
    """Clean whitespace and normalize text."""
    if not text:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def get_absolute_url(base_url: str, link: Optional[str]) -> str:
    """Convert relative URL to absolute URL."""
    if not link:
        return ""
    return urljoin(base_url, link)


def find_table_rows(soup: BeautifulSoup) -> List[List[str]]:
    """
    Extract all rows from the first table in the soup.
    Returns list of rows, each row is a list of cell texts.
    """
    table = soup.find("table")
    if not table:
        return []

    rows = []
    for tr in table.find_all("tr"):
        cells = []
        for td in tr.find_all(["td", "th"]):
            cells.append(clean_text(td.get_text()))
        if cells:
            rows.append(cells)
    return rows


def find_links_in_table(soup: BeautifulSoup) -> List[dict]:
    """
    Extract links from table cells.
    Returns list of dicts with 'text' and 'href'.
    """
    table = soup.find("table")
    if not table:
        return []

    links = []
    for a in table.find_all("a"):
        href = a.get("href", "")
        text = clean_text(a.get_text())
        if href and text:
            links.append({"text": text, "href": href})
    return links