# URLCheck

兩個獨立的小工具，共用同一套 Google Sheets / HTTP 基礎模組：

| 目錄 | 用途 | 狀態 |
|---|---|---|
| `URLChecker/` | 檢查 Google Sheets 中的連結是否失效，結果寫回試算表 | Python 重構完成 |
| `SeminarScraper/` | 定期爬取各學會研討會資訊並寫入 Google Sheets（說明見 `SeminarScraper/README.md`） | Python 重構完成 |
| `core/` | 共用：`sheets.py`（Google Sheets 存取）、`http_client.py`（httpx 請求、重試） | |

## URLChecker

### 運作流程
1. 讀取主控試算表的「配置」與「白名單」工作表
2. 讀取每個目標工作表的網址欄（所有工作表的網址會一起去重、並行檢查）
3. 把結果寫回各自的結果欄，並清掉上次殘留、現在已不存在的列
4. 在主控試算表新增日誌工作表 `YYYY-MM-DD-HH:mm`（時區預設 Asia/Taipei）

配置表欄位（從第 2 列開始）：`B` 試算表 ID、`C` 工作表名稱、`D` 網址欄編號、`E` 結果欄編號（編號從 1 起算，與舊版相同）。

### 判定規則
| 結果 | 條件 |
|---|---|
| 成功 | 2xx / 3xx（轉址會自動跟隨），或符合白名單 |
| 失效 | HTTP 404 / 410、DNS 或連線失敗、頁面內容含失效關鍵字 |
| 待確認 | 401/403/429、其他 4xx、5xx、逾時、SSL 憑證問題、轉址過多 |
| 格式錯誤 | 不是有效的 http(s) 網址 |

- 逾時、連線錯誤、429/5xx 會自動重試（預設 2 次，指數退避）。
- 缺少 `https://` 但看起來像網域的字串會自動補上。
- 白名單為前綴比對；只寫網域時（如 `https://example.com`）會要求邊界，不會誤放行 `https://example.com.evil.net`。
- 只有設定關鍵字時才會下載頁面內容，且最多讀取 256 KB；PDF 等非文字內容不做關鍵字比對。

### 與舊版（index.js）的差異
- 新增「待確認」狀態；格式錯誤的列會寫入「格式錯誤」（舊版留空）。若要維持舊版的兩種狀態，可設定
  `URLCHECK_LABEL_UNCERTAIN=成功`（或 `失效`）與 `URLCHECK_LABEL_INVALID` 對應文字。
- 失效關鍵字預設停用（舊版的 `your_keyword_here` 是未設定的預設值）。
- 單一網域同時最多 2 個請求，降低被封鎖機率。
- 日誌表頭與資料欄位對齊；新增「待確認」「錯誤」區段。
- 任一工作表讀取／寫回失敗時，程式以非 0 結束，Actions 會顯示失敗；log 最後與 Actions 執行摘要會列出是哪個工作表、什麼錯誤。
- 結果以「每個試算表一次批次寫入」的方式寫回（舊版每個工作表 2 次呼叫），避免撞到 Google Sheets 每分鐘寫入配額；批次失敗時會自動退回逐一寫入，找出問題工作表。
- 網址路徑中的空白會編碼為 `%20`（與舊版一致）；同一格有多個網址、非網址文字等會標為「格式錯誤」，原因寫在日誌工作表與 Actions 摘要。
- 日誌與狀態會顯示在 GitHub Actions 的執行摘要。

### 環境變數
| 名稱 | 預設 | 說明 |
|---|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | — | 服務帳號 JSON 字串（Actions 用） |
| `GOOGLE_CREDENTIALS_FILE` | `credentials.json` | 本機用憑證檔路徑 |
| `CONFIG_SPREADSHEET_ID` | 舊版寫死的 ID | 主控試算表 |
| `URLCHECK_KEYWORDS` | 空（停用） | 失效關鍵字，多個以 `\|\|` 分隔 |
| `URLCHECK_TIMEOUT` | 10 | 單次請求逾時（秒） |
| `URLCHECK_MAX_RETRIES` | 2 | 暫時性錯誤重試次數 |
| `URLCHECK_CONCURRENCY` / `URLCHECK_PER_HOST` | 10 / 2 | 全域／單一網域併發數 |
| `URLCHECK_VERIFY_SSL` | true | 是否驗證 SSL 憑證 |
| `URLCHECK_TZ` | Asia/Taipei | 日誌工作表名稱使用的時區 |
| `URLCHECK_LOG_KEEP` | 0 | 只保留最近 N 張日誌工作表，0 = 全部保留 |
| `URLCHECK_LOG_SUCCESS` | true | 日誌是否列出成功網址 |
| `URLCHECK_LABEL_OK/DEAD/UNCERTAIN/INVALID` | 成功/失效/待確認/格式錯誤 | 寫回的狀態文字 |

### 本機執行
```bash
pip install -r requirements-dev.txt
cp /path/to/service-account.json credentials.json   # 已在 .gitignore
python -m URLChecker
pytest                                               # 跑測試
```
