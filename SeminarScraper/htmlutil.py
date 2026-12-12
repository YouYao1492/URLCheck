"""共用 HTML 工具。"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .dates import strip_dates

_LOCATION = re.compile(r"[A-Z][A-Za-z.'\- ]+(?:,\s*[A-Za-z.'\- ]+){1,2}")


def get_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:  # noqa: BLE001 - lxml 不可用時退回內建 parser
        return BeautifulSoup(html, "html.parser")


def clean_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", text).strip() if text else ""


def absolute_url(base: str, link: str | None) -> str:
    return urljoin(base, link) if link else ""


def truncate(text: str, limit: int = 100) -> str:
    return text[:limit] + "..." if len(text) > limit else text


def heading_title(block: Tag) -> str:
    """區塊中第一個 h2~h5 / strong 的文字。"""
    for name in ("h2", "h3", "h4", "h5", "strong"):
        tag = block.find(name)
        if tag:
            return clean_text(tag.get_text())
    return ""


def first_link(block: Tag, base: str) -> str:
    """區塊中第一個可用連結（排除 javascript:）。"""
    for a in block.find_all("a", href=True):
        href = a.get("href", "")
        if href and "javascript:" not in href:
            return absolute_url(base, href)
    return ""


def describe(text: str, title: str, limit: int = 200) -> str:
    """從區塊全文中移除標題與日期字串，剩下的當作活動描述（截斷）。"""
    rest = text.replace(title, " ") if title else text
    return truncate(clean_text(strip_dates(rest)), limit)


def find_location(strings, exclude: str = "") -> str:
    """在一組文字片段中找「城市, 州/國家」樣式的地點（逐段比對，不會把相鄰文字併進來）。"""
    for raw in strings:
        frag = clean_text(strip_dates(raw)).strip(" |-–•·")
        if not frag or frag == exclude or len(frag) > 60:
            continue
        if _LOCATION.fullmatch(frag):
            return frag
    return ""
