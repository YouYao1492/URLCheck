# URLCheck

兩個獨立的小工具，共用同一套 Google Sheets / HTTP 基礎模組：

| 目錄 | 用途 | 狀態 |
|---|---|---|
| `URLChecker/` | 檢查 Google Sheets 中的連結是否失效，結果寫回試算表 | Python 重構完成 |
| `SeminarScraper/` | 定期爬取各學會研討會資訊並寫入 Google Sheets（說明見 `SeminarScraper/README.md`） | Python 重構完成 |
| `core/` | 共用：`sheets.py`（Google Sheets）、`http_client.py`（httpx、重試）、`browser.py`（Playwright 瀏覽器）、`antibot.py`（驗證頁偵測） | |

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

### Google Sheets 配額（每分鐘 60 次讀取、60 次寫入）
URLChecker 會處理上百個工作表，所以做了這些處理：
- **批次讀取**：依試算表分組，一次 API 呼叫讀回該試算表所有目標工作表的網址欄與目前的狀態欄，呼叫次數 = 試算表數量，而不是工作表數量。
- **沒變動就不寫**：狀態與上次相同的工作表完全不寫入；有變動的才依試算表批次寫入（上次多出來的舊狀態也在同一次寫入中清掉）。日誌工作表會列出「更新的工作表」與「無變動略過」的數量。
- **限速與退避**：讀取相隔 1.1 秒（約每分鐘 54 次）、寫入相隔 1 秒；仍遇到 429 時依 20、40、60、80 秒退避重試，而不是立刻放棄。
- 讀不到某個工作表（名稱不存在、無權限）時，批次讀取會自動退回逐一讀取，只有那一個工作表記為錯誤。
- 試算表數量很多時，光是讀取就需要「試算表數 × 1.1 秒」；可用 `URLCHECK_READ_DELAY` 調整，但不要低於 1.0。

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
| `URLCHECK_READ_DELAY` | 1.1 | 讀取 Google Sheets 的最小間隔（秒） |
| `URLCHECK_LABEL_OK/DEAD/UNCERTAIN/INVALID` | 成功/失效/待確認/格式錯誤 | 寫回的狀態文字 |

### 本機執行
```bash
pip install -r requirements-dev.txt
cp /path/to/service-account.json credentials.json   # 已在 .gitignore
python -m URLChecker
pytest                                               # 跑測試
```

## 排程與監控（GitHub Actions）

| Workflow | 排程 | 說明 |
|---|---|---|
| `scrape.yml` | 每天 00:00 UTC | SeminarScraper |
| `url-checker.yml` | 每週六 16:00 UTC（台灣週日 00:00） | URLChecker |
| `keepalive.yml` | 每月 1 日 | 保活：避免 GitHub 因 repo 閒置 60 天而停用排程 |
| `tests.yml` | push / PR | pytest |

### Healthchecks.io（漏跑、失敗通知）
1. 在 healthchecks.io 為**每個排程各建立一個 check**（兩者排程週期不同，不要共用同一個 URL，否則一邊壞掉會被另一邊的成功 ping 蓋掉）。
   - Schedule：Simple，**Period 7 days、Grace Time 1 day**（只要求每週至少執行一次；想更快發現問題可把 scrape 的 Period 改成 1 day、Grace 12 hours）。
   - 在 Integrations 勾選要通知的管道（Email 等）。
2. 把各 check 的 ping URL 存成 GitHub Secrets（Settings → Secrets and variables → Actions → New repository secret）：
   - `HC_PING_SCRAPER`：SeminarScraper 的 check
   - `HC_PING_URLCHECKER`：URLChecker 的 check
   ping URL 知道的人都能送出假的「成功」訊號，所以**不要寫進程式碼或 repo**。沒設定 secret 時會自動略過，不影響執行。
3. 每次執行會依序送出 `start`（開始）、`success` 或 `fail`（結束，fail 的內容附上該次 Actions 執行連結）。開始後一直沒收到結束訊號（例如卡住、被取消）也會在寬限時間後通知。

> 注意：SeminarScraper 在任一來源失敗時會以失敗結束，所以也會觸發 `fail` 通知。永久壞掉的來源請在 `config.py` 停用，避免天天通知。

### 保活（keepalive.yml）
- 每月檢查一次；最近一次 commit 距今 15 天以上才會提交 `.github/keepalive` 標記檔（最壞情況間隔約 46 天，小於 60 天）。
- 同時會重新啟用已被 GitHub 因閒置而停用的 workflow。
- 需要能直接 push 到預設分支。若預設分支有「必須透過 PR」的保護規則，push 會失敗，需要為 `github-actions[bot]` 開例外，或改用具權限的 token。
- 保活 workflow 自己如果已經被停用，不會自動醒來；部署後請先在 Actions 頁面手動執行一次（Run workflow），確認能成功。

## 首次部署檢查清單

1. **GitHub Secrets**（Settings → Secrets and variables → Actions）
   - `GOOGLE_SERVICE_ACCOUNT_JSON`：服務帳號金鑰 JSON 全文（SeminarScraper 用）
   - `GOOGLE_CREDENTIALS`：同上（URLChecker 用，沿用既有名稱）
   - `SPREADSHEET_ID`、`SHEET_NAME`：研討會試算表的 ID 與分頁名稱
   - `HC_PING_SCRAPER`、`HC_PING_URLCHECKER`：Healthchecks（選用）
2. **Google 端**：該 Google Cloud 專案已啟用 Google Sheets API；**把試算表「共用」給服務帳號的 email（編輯者）**，否則會 403。
3. **先試跑**：Actions → Seminar Scraper → Run workflow → 勾選 `dry_run`。
   - 看執行頁面的 Summary：每個來源的狀態、使用 http 或 browser、筆數、失敗原因。
   - 下載 Artifacts `scraper-diagnostics-…`：`seminars.csv`（將寫入的內容，用 Excel 開）、`sources.json`、
     `snapshots/`（每個抓到的頁面；`index.tsv` 記錄檔名對應的網址與狀態碼，被擋的頁面也會存）。
   - 某來源失敗或內容不對時，把對應的 snapshot 檔案給我，就能針對性修正。
4. 試跑沒問題後，**不勾選 `dry_run`** 再跑一次，正式寫入試算表，檢查第 1 列沒被動到、欄位正確。
5. 想評估國際來源（DIA Global、PhRMA、ISPE、DIA Webinar，尚未驗證）：試跑時再勾選 `experimental`。
6. 之後每天自動執行；失敗會讓 workflow 變紅，並由 Healthchecks 通知。

### 常見錯誤對照
| 訊息 | 原因與處理 |
|---|---|
| `The caller does not have permission` / 403 | 試算表沒有共用給服務帳號 |
| `Unable to parse range` | `SHEET_NAME` 與分頁名稱不一致 |
| `未設定 SPREADSHEET_ID` | 缺少 Secret `SPREADSHEET_ID` |
| `無法讀取現有資料… 為避免覆蓋資料而中止` | 分頁名稱錯誤或權限不足；程式不會寫入任何東西 |
| 某來源 `HTTP 403` 或「防爬蟲驗證頁」 | Actions 的資料中心 IP 被擋；看該來源的 snapshot，必要時把 `fetch` 設為 `"browser"` 或停用該來源 |
| 所有來源都是 `ConnectError` | runner 網路暫時異常，重跑；仍失敗請看 snapshot 與 Summary |
| `Executable doesn't exist` / 無法啟動瀏覽器 | `playwright install --with-deps chromium` 步驟失敗，看該步驟的記錄 |
