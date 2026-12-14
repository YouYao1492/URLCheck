"""共用 HTML 工具。"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .dates import date_range, normalize_text, strip_dates

_LOCATION = re.compile(r"[A-Z][A-Za-z.'\- ]+(?:,\s*[A-Za-z.'\- ]+){1,2}")


def get_soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:  # noqa: BLE001 - lxml 不可用時退回內建 parser
        return BeautifulSoup(html, "html.parser")


def clean_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", normalize_text(text)).strip() if text else ""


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


# ---------------- 文字行與「標籤：值」抽取 ----------------
_BLOCK_TAGS = ("p", "div", "li", "ul", "ol", "tr", "table", "h1", "h2", "h3", "h4", "h5", "h6",
               "section", "article", "blockquote", "figure")


def block_lines(node: Tag) -> list[str]:
    """把一個區塊轉成「一行一段」的文字：<br> 與區塊標籤都會換行，行內標籤（strong、span）不換行。"""
    import copy
    root = copy.copy(node)
    for br in root.find_all("br"):
        br.replace_with("\n")
    for tag in root.find_all(_BLOCK_TAGS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    lines = (clean_text(line) for line in normalize_text(root.get_text()).split("\n"))
    return [line for line in lines if line]


_LABEL = re.compile(
    r"^[\s•·●■▪◆◇\-–—*※]*(?:[\d一二三四五六七八九十]+\s*[.、)）]\s*)?"
    r"(?P<label>[^：:｜|\n]{1,12}?)\s*[：:｜|]\s*(?P<value>.*)$"
)
_ENUM = re.compile(r"^\s*(?:\d+|[一二三四五六七八九十]+)\s*[.、)）]\s*")
_BUTTON_TEXT = re.compile(r"^[【\[]?\s*(?:點此|立即|線上|請)*\s*(?:報名|註冊)(?:連結|網址)?\s*[】\]]?$")
_GREETING = re.compile(r"您好|敬啟者|^Dear\b|^各位.{0,12}(先進|會員|朋友|夥伴)")


def labeled_values(lines: list[str]) -> dict[str, str]:
    """把「標籤：值」「標籤｜值」的行轉成 dict（同標籤取第一個；值在下一行時往下找）。"""
    out: dict[str, str] = {}
    for i, line in enumerate(lines):
        m = _LABEL.match(line)
        if not m:
            continue
        label = re.sub(r"\s+", "", m.group("label"))
        value = m.group("value").strip()
        if not value and i + 1 < len(lines) and not _LABEL.match(lines[i + 1]):
            value = lines[i + 1]
        out.setdefault(label, value)
    return out


DATE_LABELS = ("活動日期", "舉辦日期", "會議日期", "課程日期", "活動時間", "舉辦時間", "日期", "時間")
PLACE_LABELS = ("活動地點", "舉辦地點", "會議地點", "地點")
ORG_LABELS = ("主辦單位", "主辦機構", "主辦")


def pick(labels: dict[str, str], names: tuple[str, ...], need=None) -> str:
    """依優先順序取第一個存在（且通過 need 檢查）的標籤值。"""
    for name in names:
        value = labels.get(name, "")
        if value and (need is None or need(value)):
            return value
    return ""


def event_fields(lines: list[str]):
    """從文字行抽出 (開始日, 結束日, 地點, 主辦單位)；抽不到的欄位為 None / 空字串。"""
    labels = labeled_values(lines)
    start, end = date_range(pick(labels, DATE_LABELS, need=lambda v: date_range(v)[0] is not None))
    return start, end, pick(labels, PLACE_LABELS), pick(labels, ORG_LABELS)


def summarize(lines: list[str], limit: int = 200, drop: tuple[str, ...] = ()) -> str:
    """取前幾段「敘述性文字」當描述：略過問候語，以及日期／地點／主辦單位這類標籤行。"""
    skip = set(DATE_LABELS + PLACE_LABELS + ORG_LABELS)
    kept = []
    for line in lines:
        line = _ENUM.sub("", line)
        if _GREETING.search(line) or _BUTTON_TEXT.match(line) or line in drop or len(line) < 4:
            continue
        m = _LABEL.match(line)
        if m and re.sub(r"\s+", "", m.group("label")) in skip:
            continue
        kept.append(line)
    return truncate(clean_text(" ".join(kept)), limit)


def online_hint(title: str) -> str:
    """標題寫了「線上」「webinar」而內文沒有地點時，把地點標成「線上」。"""
    return "線上" if re.search(r"線上|webinar|online|視訊", title, re.I) else ""


def table_columns(table: Tag) -> dict[str, int]:
    """依表頭文字找欄位位置（例如 {"日期": 1, "活動名稱": 2}），避免站方多加一欄就整個錯位。"""
    first = table.find("tr")
    if first is None:
        return {}
    return {clean_text(c.get_text()): i for i, c in enumerate(first.find_all(["th", "td"])) if clean_text(c.get_text())}


def cell_text(cells: list, columns: dict[str, int], name: str) -> str:
    i = columns.get(name)
    return clean_text(cells[i].get_text()) if i is not None and i < len(cells) else ""
