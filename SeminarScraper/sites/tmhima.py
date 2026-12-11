"""
TMHIMA (台灣病歷資訊管理學會) seminar scraper.
URL: https://www.tmhima.org.tw/publicUI/D/D102.aspx

The page uses ASP.NET __doPostBack for activity links.
We need to POST to get the detail page which contains actual activity date and location.
"""
import re
from typing import List, Optional

import requests
from bs4 import BeautifulSoup

from ..utils.http_client import fetch_html
from ..utils.parser import clean_text, get_absolute_url, get_soup
from .models import Seminar

URL = "https://www.tmhima.org.tw/publicUI/D/D102.aspx"
SOURCE_NAME = "TMHIMA"
BASE_URL = "https://www.tmhima.org.tw"


def _parse_date_tw(date_str: str) -> str:
    """Parse Taiwan date format YYYY/MM/DD to YYYY-MM-DD."""
    if not date_str:
        return ""
    match = re.match(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})", date_str)
    if match:
        year, month, day = match.groups()
        return f"{year}-{int(month):02d}-{int(day):02d}"
    return date_str


def _get_detail_page(session: requests.Session, main_url: str, event_target: str,
                     viewstate: str, eventvalidation: str, viewstategen: str) -> Optional[BeautifulSoup]:
    """
    POST to simulate __doPostBack and get the detail page.
    Returns BeautifulSoup of the detail page, or None on failure.
    """
    data = {
        '__EVENTTARGET': event_target,
        '__EVENTARGUMENT': '',
        '__VIEWSTATE': viewstate,
        '__EVENTVALIDATION': eventvalidation,
        '__VIEWSTATEGENERATOR': viewstategen,
    }

    try:
        resp = session.post(main_url, data=data, timeout=15)
        resp.raise_for_status()
        return BeautifulSoup(resp.text, 'html.parser')
    except Exception as e:
        print(f"[{SOURCE_NAME}] Failed to get detail page: {e}")
        return None


def _extract_activity_info(detail_soup: BeautifulSoup, title: str) -> dict:
    """
    Extract activity date and location from the detail page.
    The detail page has an "活動場次設定" table with columns:
    天數 | 日期 | 地點 | 區域 | 積分 | 人數限制 | 積分類別
    """
    info = {
        'date': '',
        'location': '未提供',
        'link': '',
    }

    # Get form action for detail page URL
    form = detail_soup.find('form')
    if form:
        action = form.get('action', '')
        if action:
            info['link'] = get_absolute_url(BASE_URL, action)

    # Find the "活動場次設定" table
    # Look for table containing date and location columns
    tables = detail_soup.find_all('table')
    for table in tables:
        # Check if this is the sessions table
        header_text = table.get_text(strip=True)
        if '天數' in header_text and '日期' in header_text and '地點' in header_text:
            rows = table.find_all('tr')
            for row in rows[1:]:  # Skip header
                cells = row.find_all('td')
                if len(cells) >= 3:
                    # Extract date from the date column
                    date_text = clean_text(cells[1].get_text())
                    date = _parse_date_tw(date_text)
                    if date:
                        info['date'] = date

                    # Extract location from the location column
                    location_text = clean_text(cells[2].get_text())
                    if location_text and location_text != '地點':
                        info['location'] = location_text

                    # Only need the first session
                    if info['date']:
                        break
            if info['date']:
                break

    # If no sessions table found, try to find date in the page text
    if not info['date']:
        # Look for date patterns in the page
        page_text = detail_soup.get_text()
        date_match = re.search(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})", page_text)
        if date_match:
            info['date'] = _parse_date_tw(date_match.group(0))

    return info


def parse(url: str = URL) -> List[Seminar]:
    """
    Parse TMHIMA activity list page.
    The page uses ASP.NET __doPostBack for activity links.
    We need to POST to get detail pages with actual activity dates and locations.
    """
    html = fetch_html(url)
    if not html:
        print(f"[{SOURCE_NAME}] Failed to fetch page: {url}")
        return []

    soup = get_soup(html)
    seminars = []

    # Extract ASP.NET form fields
    viewstate = soup.find('input', {'id': '__VIEWSTATE'})
    eventvalidation = soup.find('input', {'id': '__EVENTVALIDATION'})
    viewstategen = soup.find('input', {'id': '__VIEWSTATEGENERATOR'})

    if not viewstate or not eventvalidation:
        print(f"[{SOURCE_NAME}] Missing ASP.NET form fields")
        return []

    # Create a session for POST requests
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (compatible; TaiwanSeminarScraper/1.0)"
    })

    # Find the activity table
    table = soup.find('table', id=lambda x: x and 'GridView1' in x)
    if not table:
        print(f"[{SOURCE_NAME}] No activity table found")
        return []

    # Parse each activity row
    rows = table.find_all('tr', class_='row')
    for row in rows:
        # Get activity title and link
        title_link = row.find('a', id=lambda x: x and 'link_actname' in x)
        if not title_link:
            continue

        title = clean_text(title_link.get_text())
        href = title_link.get('href', '')

        # Extract __doPostBack event target
        match = re.search(r"__doPostBack\('([^']+)'", href)
        if not match:
            print(f"[{SOURCE_NAME}] Skipping non-postback link: {title}")
            continue

        event_target = match.group(1)

        # POST to get detail page
        detail_soup = _get_detail_page(
            session, url, event_target,
            viewstate['value'], eventvalidation['value'],
            viewstategen['value'] if viewstategen else ''
        )

        if not detail_soup:
            print(f"[{SOURCE_NAME}] Failed to get detail for: {title}")
            continue

        # Extract activity info from detail page
        info = _extract_activity_info(detail_soup, title)

        seminars.append(Seminar(
            title=title,
            date=info['date'] if info['date'] else '未提供',
            location=info['location'],
            link=info['link'] if info['link'] else url,
            source=SOURCE_NAME,
        ))

        # Small delay between requests
        import time
        time.sleep(1)

    print(f"[{SOURCE_NAME}] Found {len(seminars)} seminars")
    return seminars