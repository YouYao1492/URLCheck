"""偵測「防爬蟲驗證頁」：HTTP 狀態碼是 200 也可能拿到的是驗證頁，而不是真正的內容。"""
from __future__ import annotations

import re

_TITLES = (
    "just a moment", "attention required", "access denied", "pardon our interruption",
    "are you a robot", "verify you are human", "security check", "请稍候", "請稍候",
)
_BODY_MARKERS = (
    "checking your browser", "enable javascript and cookies to continue", "cf-browser-verification",
    "px-captcha", "_incapsula_resource", "please enable js and disable any ad blocker",
)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)
_SMALL_PAGE = 60_000      # 驗證頁通常很小；超過這個大小就不依內文關鍵字判斷，避免誤判正常頁面


def looks_blocked(html: str | None) -> bool:
    if not html:
        return False
    m = _TITLE_RE.search(html[:8000])
    title = m.group(1).strip().lower() if m else ""
    if title and any(t in title for t in _TITLES):
        return True
    return len(html) < _SMALL_PAGE and any(b in html.lower() for b in _BODY_MARKERS)
