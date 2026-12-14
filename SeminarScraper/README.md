# SeminarScraper

每天抓取各學會網站的研討會／活動資訊，整理後寫入 Google Sheets。

## 來源（`config.py` 的 `SITES`）
台灣六個網站依站方**真實頁面**撰寫 parser，並以 `tests/fixtures/` 中的實際頁面驗證：

| 來源 | 列表 | 活動日期／地點的來源 | 報名起訖 |
|---|---|---|---|
| TMHIMA | ASP.NET GridView（每筆需 POST 取詳情） | 詳情頁的「活動場次」表 | 列表欄位（詳情頁為準） |
| TCHE | GridView，欄位依表頭名稱判斷 | 列表欄位 + 詳情頁日期表 | 詳情頁「網路報名截止日期」 |
| BMES | 列表依日期排序，標題會被截斷 | 列表 + 詳情頁（完整標題、主辦單位） | 內文「報名期限」（民國年） |
| TRPMA | 表格（欄位依表頭名稱判斷） | 列表 + 詳情頁側欄 | 內文有寫才填 |
| DCB | 列表日期是**發佈日** | 詳情頁內文「日期｜…」「地點：…」 | 內文有寫才填 |
| Taiwan BIO | 最新消息（含公告），先依標題過濾出活動 | 詳情頁內文；標題只有月日時用發佈日推算年份 | 內文有寫才填 |

國際網站（DIA Global、PhRMA、ISPE、DIA Webinar）目前**沒有樣本頁**，parser 仍是依常見版面推測的寬鬆版本，尚未驗證；
IBMI 無法存取、IFPMA 只有過去活動，已停用。

- 日期支援西元（`2026/12/04`、`2026年12月4日`）、**民國年**（`115年12月18日`、`115/12/18`），並會移除零寬空白字元。
- 列表依日期排序的網站，會翻頁到「這一頁最舊的活動已早於保留範圍」為止（每站最多 3～4 頁）；
  只抓仍在保留範圍內的活動詳情頁，減少對站方的請求。
- 詳情頁單筆讀取失敗時，保留列表上的資訊（標題、連結等），不會讓整個來源失敗；全部都失敗才算來源失敗。

## 抓取方式：HTTP 優先，必要時自動改用瀏覽器
每個來源在 `config.py` 可設 `"fetch"`：

| 值 | 行為 |
|---|---|
| `"auto"`（預設） | 先用 HTTP；**被擋（403/429/5xx）、拿到防爬蟲驗證頁、頁面結構不符、或解析出 0 筆**時，自動改用 Playwright 瀏覽器重抓 |
| `"http"` | 只用 HTTP（TMHIMA 用這個，因為它是 ASP.NET postback，HTTP 就夠） |
| `"browser"` | 一律用瀏覽器（確定需要 JavaScript 才會出現內容的網站） |

另可選填 `"wait_for": "<CSS selector>"`（等這個元素出現才讀取內容）與 `"scroll": True`（捲動頁面以載入延遲內容）。

- 瀏覽器是**用到才啟動**；大部分日子若 HTTP 都成功，完全不會開瀏覽器。
- 瀏覽器會等 JavaScript 型的驗證頁（如 "Just a moment..."）自動通過；**不會也無法解 CAPTCHA**。
  GitHub Actions 使用的是資料中心 IP，部分網站會直接封鎖，這種情況瀏覽器也過不了，
  會被記為該來源失敗並沿用舊資料。
- Actions 的執行摘要會列出每個來源實際使用的方式（http / browser）與備援原因。
- 本機需要先 `pip install playwright` 並執行 `playwright install chromium`；`SCRAPER_BROWSER=false` 可完全關閉。

## 輸出欄位
`活動名稱 | 主辦單位 | 實際活動日期 | 實際活動地點 | 報名開始 | 報名截止 | 活動描述 | 詳情連結 | 來源網站 | 是否研討會 | 匹配關鍵詞 | 是否逾期`

- **主辦單位**：頁面有逐筆資料就用（如 TRPMA），否則用 `SITES[...]["organizer"]`。
- **實際活動日期**：`YYYY-MM-DD`，多日活動為 `YYYY-MM-DD ~ YYYY-MM-DD`。DCB、Taiwan BIO、BMES 列表上的日期可能是發布日，標題內若寫了日期則優先採用。
- **報名開始／截止**：只在頁面文字出現「報名期間／報名截止／Registration deadline」等字樣時才填，找不到就留空（不猜測）。
- **是否研討會／匹配關鍵詞**：活動名稱或描述含 `config.DEFAULT_KEYWORDS` 任一關鍵字即為「是」；可用環境變數 `SCRAPER_KEYWORDS`（以 `||` 分隔）覆寫。所有活動都會寫入，用此欄篩選。
- **是否逾期**：活動結束日（沒有則開始日）早於今天（Asia/Taipei）為「是」；沒有日期則留空。

## 試算表寫入規則
- 表頭在第 `SCRAPER_HEADER_ROW` 列（預設 2），**表頭以上的列不會被修改**；資料從表頭下一列開始。
- 先寫入新資料，再清除多餘的舊列。排序：未逾期（近→遠）、無日期、已逾期（新→舊）。
- 某個來源抓取失敗（逾時、被擋、頁面結構不符，或回傳 0 筆但試算表原本有資料）時，**沿用該來源在試算表上尚未逾期的舊資料**，不會被清空；程式最後以非 0 結束，Actions 顯示失敗（`SCRAPER_FAIL_ON_ERROR=false` 可關閉）。
- 所有來源都失敗時完全不寫入。無法讀取現有資料（例如分頁名稱錯誤）時也會中止，避免覆蓋資料。
- 若 J~L 欄想用試算表公式自己算，設 `SCRAPER_WRITE_COMPUTED=false`，程式只寫 A~I 欄。

## 環境變數
| 名稱 | 預設 | 說明 |
|---|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | — | 服務帳號 JSON（本機也可用 `credentials.json`） |
| `SPREADSHEET_ID` | — | 目標試算表（必填） |
| `SHEET_NAME` | 研討會 | 分頁名稱 |
| `SCRAPER_HEADER_ROW` | 2 | 表頭所在列 |
| `SCRAPER_WRITE_COMPUTED` | true | 是否寫入 J~L 欄 |
| `SCRAPER_FAIL_ON_ERROR` | true | 有來源失敗時是否以非 0 結束 |
| `SCRAPER_KEYWORDS` | 內建清單 | 研討會關鍵字，`\|\|` 分隔 |
| `SCRAPER_TIMEOUT` / `SCRAPER_REQUEST_DELAY` | 15 / 1 | 逾時、同網域請求間隔（秒） |
| `SCRAPER_VERIFY_SSL` | true | 是否驗證 SSL 憑證 |
| `SCRAPER_KEEP_PAST_DAYS` | 30 | 活動結束超過幾天就不再寫入（避免表格塞滿歷史活動） |
| `SCRAPER_DRY_RUN` | false | 試跑：只抓取並輸出檔案，不讀寫 Google Sheets（不需要憑證）；也可用 `--dry-run` |
| `SCRAPER_EXPERIMENTAL` | false | 納入標記為 experimental（尚未驗證）的來源；也可用 `--experimental` |
| `SCRAPER_OUTPUT_DIR` | output | 輸出 `seminars.csv` 與 `sources.json` 的資料夾（設為空字串可關閉） |
| `SCRAPER_SNAPSHOT_DIR` | （空） | 非空時保存每個抓到的頁面（含被擋的回應），Actions 預設為 `snapshots` |
| `SCRAPER_BROWSER` | true | 是否允許使用瀏覽器（備援與 `"browser"` 來源） |
| `SCRAPER_BROWSER_TIMEOUT` / `SCRAPER_CHALLENGE_WAIT` | 30 / 15 | 瀏覽器載入逾時、等待驗證頁通過的上限（秒） |
| `SCRAPER_TZ` | Asia/Taipei | 判斷「是否逾期」的時區 |

## 新增或維護一個來源
1. 在 `config.py` 的 `SITES` 加一筆（`key`、`name`、`organizer`、`url`、`enabled`）。
2. 新增 `sites/<key>.py`（只用 `fetcher.get_html()` / `fetcher.post_form()`，不用管 HTTP 還是瀏覽器），提供純函式 `parse(html, url) -> list[Seminar]` 和
   `async def scrape(fetcher, url)`；頁面結構不符時 `raise SourceError(...)`，不要回傳空清單。
3. 在 `tests/test_scraper_sites.py` 加一份 HTML 範本測試。網站改版時，先更新範本再改 parser。

## 本機執行
```bash
pip install -r requirements-dev.txt
python -m playwright install chromium
export SPREADSHEET_ID=... SHEET_NAME=研討會
python -m SeminarScraper        # 需要 credentials.json 或 GOOGLE_SERVICE_ACCOUNT_JSON
pytest
```
