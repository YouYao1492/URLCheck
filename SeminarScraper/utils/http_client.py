"""
Unified HTTP client module with retry logic and User-Agent handling.
Designed for GitHub Actions environment (no browser, no persistent storage).
"""
import time
from typing import Optional

import requests

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (compatible; TaiwanSeminarScraper/1.0)"
})


def fetch_html(url: str, max_retries: int = 3, timeout: int = 15) -> Optional[str]:
    """
    Fetch HTML content from a URL with retry logic.

    Args:
        url: The URL to fetch
        max_retries: Number of retry attempts (default: 3)
        timeout: Request timeout in seconds (default: 15)

    Returns:
        HTML content as string, or None if all retries failed
    """
    for attempt in range(max_retries):
        try:
            resp = SESSION.get(url, timeout=timeout)
            resp.raise_for_status()
            # Add a small delay to avoid being blocked
            time.sleep(1)
            return resp.text
        except requests.exceptions.RequestException as e:
            if attempt == max_retries - 1:
                print(f"Failed to fetch {url}: {e}")
                return None
            wait_time = 2 ** attempt
            print(f"Retry {attempt + 1}/{max_retries} for {url} in {wait_time}s...")
            time.sleep(wait_time)
    return None


def fetch_json(url: str, max_retries: int = 3, timeout: int = 15) -> Optional[dict]:
    """
    Fetch JSON content from a URL with retry logic.

    Args:
        url: The URL to fetch
        max_retries: Number of retry attempts (default: 3)
        timeout: Request timeout in seconds (default: 15)

    Returns:
        JSON response as dict, or None if all retries failed
    """
    for attempt in range(max_retries):
        try:
            resp = SESSION.get(url, timeout=timeout)
            resp.raise_for_status()
            time.sleep(1)
            return resp.json()
        except (requests.exceptions.RequestException, ValueError) as e:
            if attempt == max_retries - 1:
                print(f"Failed to fetch JSON from {url}: {e}")
                return None
            wait_time = 2 ** attempt
            print(f"Retry {attempt + 1}/{max_retries} for {url} in {wait_time}s...")
            time.sleep(wait_time)
    return None