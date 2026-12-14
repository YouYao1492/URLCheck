"""SeminarScraper 設定：來源網站清單 + 執行參數（環境變數可覆寫）。"""
from __future__ import annotations

import os
from dataclasses import dataclass

# key 必須對應 SeminarScraper/sites/<key>.py
#
# 抓取方式 "fetch"（選填，預設 "auto"）：
#   "http"    只用一般 HTTP 請求
#   "auto"    先用 HTTP；被擋、頁面結構不符或解析出 0 筆時，自動改用 Playwright 瀏覽器重抓
#   "browser" 一律用瀏覽器（確定需要 JavaScript 的網站）
# "experimental": True 表示尚未用真實頁面驗證的來源；預設不抓取，需設 SCRAPER_EXPERIMENTAL=true 才會納入。
# 另可選填 "wait_for"（等待此 CSS selector 出現再讀取）、"scroll": True（捲動頁面以載入延遲內容）。
SITES: dict[str, dict] = {
    # --- 台灣學會 ---
    "tmhima":    {"name": "TMHIMA",     "organizer": "社團法人台灣病歷資訊管理學會",   "url": "https://www.tmhima.org.tw/publicUI/D/D102.aspx", "enabled": True, "fetch": "http"},
    "tche":      {"name": "TCHE",       "organizer": "社團法人台灣醫務管理學會",   "url": "https://www.tche.org.tw/newUI/D1/D10001.aspx",   "enabled": True},
    "taiwanbio": {"name": "Taiwan BIO", "organizer": "社團法人台灣生物產業發展協會",   "url": "https://taiwanbio.org.tw/zhtw/news/list",        "enabled": True},
    "dcb":       {"name": "DCB",        "organizer": "財團法人生物技術開發中心", "url": "https://www.dcb.org.tw/post_categories/2",       "enabled": True},
    "trpma":     {"name": "TRPMA",      "organizer": "台灣研發型生技新藥發展協會", "url": "https://trpma.org.tw/cmn/events",              "enabled": True},
    "ibmi":      {"name": "IBMI",       "organizer": "生醫產業創新推動方案",   "url": "https://ibmi.taiwan-healthcare.org/",            "enabled": False},  # 目前無法存取
    "bmes":      {"name": "BMES",       "organizer": "中華民國生物醫學工程學會",       "url": "https://www.bmes.org.tw/seminar.php",            "enabled": True},
    # --- 國際學會 ---
    "dia_global":  {"name": "DIA Global",  "organizer": "DIA (Drug Information Association)", "url": "https://www.diaglobal.org/en/general/global-events",              "enabled": True, "experimental": True},
    "phrma":       {"name": "PhRMA",       "organizer": "PhRMA",                              "url": "https://phrma.org/events?page=1",                                  "enabled": True, "experimental": True},
    "ispe":        {"name": "ISPE",        "organizer": "ISPE",                               "url": "https://ispe.org/",                                                "enabled": True, "experimental": True},
    "dia_webinar": {"name": "DIA Webinar", "organizer": "DIA (Drug Information Association)", "url": "https://www.diaglobal.org/en/course-listing/webinar/listing",     "enabled": True, "experimental": True},
    "ifpma":       {"name": "IFPMA",       "organizer": "IFPMA",                              "url": "https://www.ifpma.org/past-events/",                               "enabled": False},  # 只有過去活動
}

# 「是否研討會」的判斷關鍵字：活動名稱或描述含任一個即為「是」，命中的詞會列在「匹配關鍵詞」欄。
# 英文詞以單字邊界比對（course 不會命中 discourse）。
DEFAULT_KEYWORDS: tuple[str, ...] = (
    "研討會", "論壇", "講座", "工作坊", "說明會", "座談", "研習", "培訓", "課程", "年會", "大會", "會議",
    "演講", "講堂", "分享會", "交流會",
    "seminar", "webinar", "workshop", "symposium", "conference", "forum", "summit",
    "congress", "training", "course", "annual meeting",
)


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else None


def _env_int(name: str, default: int) -> int:
    value = _env(name)
    return int(value) if value is not None else default


def _env_float(name: str, default: float) -> float:
    value = _env(name)
    return float(value) if value is not None else default


def _env_bool(name: str, default: bool) -> bool:
    value = _env(name)
    return default if value is None else value.lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    spreadsheet_id: str = ""
    sheet_name: str = "研討會"
    header_row: int = 2                    # 表頭所在列；其上方的列（如第 1 列的統計）不會被修改
    write_computed_columns: bool = True    # False：只寫 A~I 欄，J~L（是否研討會、匹配關鍵詞、是否逾期）交給試算表公式
    keywords: tuple[str, ...] = DEFAULT_KEYWORDS

    timeout: float = 15.0
    max_retries: int = 2
    retry_backoff: float = 1.0
    request_delay: float = 1.0             # 同一網域連續請求之間的間隔（秒）
    max_page_bytes: int = 5 * 1024 * 1024
    verify_ssl: bool = True

    browser_enabled: bool = True           # False：完全不使用瀏覽器（"auto" 不備援、"browser" 來源會失敗）
    browser_timeout: float = 30.0
    browser_concurrency: int = 2
    challenge_wait: float = 15.0           # 等待 JS 驗證頁自動通過的上限（秒）

    timezone: str = "Asia/Taipei"
    keep_past_days: int = 30               # 活動結束超過這麼多天就不再寫入（0 = 只留今天以後）
    fail_on_source_error: bool = True      # 任一來源失敗時，寫完資料後以非 0 結束（Actions 顯示失敗）
    experimental: bool = False             # 是否納入標記為 experimental 的來源
    dry_run: bool = False                  # 只抓取並輸出檔案，不讀寫 Google Sheets（也不需要憑證）
    output_dir: str = ""                   # 非空時輸出 seminars.csv 與 sources.json
    snapshot_dir: str = ""                 # 非空時保存每個抓到的頁面（除錯用）
    write_delay: float = 1.0

    @classmethod
    def from_env(cls) -> "Settings":
        raw = _env("SCRAPER_KEYWORDS")
        keywords = tuple(k.strip() for k in raw.split("||") if k.strip()) if raw else DEFAULT_KEYWORDS
        return cls(
            spreadsheet_id=_env("SPREADSHEET_ID") or "",
            sheet_name=_env("SHEET_NAME") or "研討會",
            header_row=_env_int("SCRAPER_HEADER_ROW", 2),
            write_computed_columns=_env_bool("SCRAPER_WRITE_COMPUTED", True),
            keywords=keywords,
            timeout=_env_float("SCRAPER_TIMEOUT", 15.0),
            request_delay=_env_float("SCRAPER_REQUEST_DELAY", 1.0),
            verify_ssl=_env_bool("SCRAPER_VERIFY_SSL", True),
            browser_enabled=_env_bool("SCRAPER_BROWSER", True),
            browser_timeout=_env_float("SCRAPER_BROWSER_TIMEOUT", 30.0),
            challenge_wait=_env_float("SCRAPER_CHALLENGE_WAIT", 15.0),
            timezone=_env("SCRAPER_TZ") or "Asia/Taipei",
            keep_past_days=_env_int("SCRAPER_KEEP_PAST_DAYS", 30),
            fail_on_source_error=_env_bool("SCRAPER_FAIL_ON_ERROR", True),
            experimental=_env_bool("SCRAPER_EXPERIMENTAL", False),
            dry_run=_env_bool("SCRAPER_DRY_RUN", False),
            output_dir=_env("SCRAPER_OUTPUT_DIR") or "output",
            snapshot_dir=_env("SCRAPER_SNAPSHOT_DIR") or "",
        )
