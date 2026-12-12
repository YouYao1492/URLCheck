# SeminarScraper

每天抓取各學會網站的研討會／活動資訊，整理後寫入 Google Sheets。

## 來源（`config.py` 的 `SITES`）
- 台灣：TMHIMA、TCHE、Taiwan BIO、DCB、TRPMA、BMES（IBMI 已停用）
- 國際：DIA Global、PhRMA、ISPE、DIA Webinar（IFPMA 只有過去活動，已停用）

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
| `SCRAPER_TZ` | Asia/Taipei | 判斷「是否逾期」的時區 |

## 新增或維護一個來源
1. 在 `config.py` 的 `SITES` 加一筆（`key`、`name`、`organizer`、`url`、`enabled`）。
2. 新增 `sites/<key>.py`，提供純函式 `parse(html, url) -> list[Seminar]` 和
   `async def scrape(fetcher, url)`；頁面結構不符時 `raise SourceError(...)`，不要回傳空清單。
3. 在 `tests/test_scraper_sites.py` 加一份 HTML 範本測試。網站改版時，先更新範本再改 parser。

## 本機執行
```bash
pip install -r requirements-dev.txt
export SPREADSHEET_ID=... SHEET_NAME=研討會
python -m SeminarScraper        # 需要 credentials.json 或 GOOGLE_SERVICE_ACCOUNT_JSON
pytest
```
