# Taiwan Seminar Scraper

自動抓取台灣多個醫學生技學會的研討會資訊，並更新到 Google Sheets。

## 功能

- 抓取以下網站的研討會/活動資訊：
  - **台灣醫學生技學會：**
    - **TCHE** (台灣臨床研究倫理學會)
    - **DCB** (財團法人生物技術開發中心)
    - **TRPMA** (台灣研發型生技新藥發展協會)
    - **Taiwan BIO** (台灣生物產業發展協會)
    - **TMHIMA** (台灣健康資訊管理學會)
    - **IBMI** (生醫產業創新推動方案) - 目前無法存取
    - **BMES** (台灣生物機電學會)
  - **國際醫藥學會：**
    - **DIA Global** (Drug Information Association) - 高優先
    - **PhRMA** (Pharmaceutical Research and Manufacturers of America)
    - **ISPE** (International Society for Pharmaceutical Engineering)
    - **DIA Webinar** - 中優先
    - **IFPMA** (International Federation of Pharmaceutical Manufacturers & Associations) - 低優先
- 使用 GitHub Actions 每日自動執行
- 將結果寫入 Google Sheets

## 專案結構

```
.
├── .github/
│   └── workflows/
│       └── scrape.yml          # GitHub Actions 排程設定
├── SeminarScraper/
│   ├── main.py                 # 主程式入口
│   ├── config.py               # 網站 URL 與欄位對應設定
│   ├── sites/
│   │   ├── __init__.py         # Seminar 資料模型與 parser 列表
│   │   ├── models.py           # Seminar dataclass
│   │   ├── tmhima.py           # TMHIMA parser
│   │   ├── tche.py             # TCHE parser
│   │   ├── taiwanbio.py        # Taiwan BIO parser
│   │   ├── dcb.py              # DCB parser
│   │   ├── trpma.py            # TRPMA parser
│   │   ├── ibmi.py             # IBMI parser
│   │   ├── bmes.py             # BMES parser
│   │   ├── dia_global.py       # DIA Global Events parser
│   │   ├── phrma.py            # PhRMA parser
│   │   ├── ispe.py             # ISPE parser
│   │   ├── dia_webinar.py      # DIA Webinar parser
│   │   └── ifpma.py            # IFPMA parser
│   └── utils/
│       ├── __init__.py
│       ├── http_client.py      # 統一 HTTP 請求模組（含重試、User-Agent）
│       ├── parser.py           # 共用 HTML 解析工具
│       └── google_sheets.py    # Google Sheets 更新模組
├── requirements.txt            # Python 依賴
├── .gitignore
└── README.md
```

## 安裝與設定

### 1. 安裝依賴

```bash
pip install -r requirements.txt
```

### 2. 設定 Google Sheets API

1. 前往 [Google Cloud Console](https://console.cloud.google.com/) 建立專案
2. 啟用 **Google Sheets API** 與 **Google Drive API**
3. 建立 **服務帳號（Service Account）**，下載 JSON 金鑰
4. 將你的 Google Spreadsheet 設為「與服務帳號 Email 共享」（編輯權限）

### 3. 設定 GitHub Secrets

在 GitHub 倉庫的 **Settings > Secrets and variables > Actions** 中新增：

| Secret | 說明 |
|--------|------|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | 服務帳號 JSON 內容（字串） |
| `SPREADSHEET_ID` | Google Spreadsheet ID（從網址中取得） |
| `SHEET_NAME` | 工作表名稱（例如 `Seminars`） |

## 使用方式

### 本地執行

```bash
# 設定環境變數
export GOOGLE_SERVICE_ACCOUNT_JSON='{"type": "service_account", ...}'
export SPREADSHEET_ID='your-spreadsheet-id'
export SHEET_NAME='Seminars'

# 執行爬蟲
python SeminarScraper/main.py
```

### GitHub Actions 自動執行

- 每日 **UTC 00:00**（台灣時間 08:00）自動執行
- 也可在 Actions 頁面手動觸發（`workflow_dispatch`）

## 輸出格式

Google Sheets 資料格式：

| 活動名稱 | 活動日期 | 活動地點 | 報名連結 | 來源網站 |
|---------|---------|---------|---------|---------|
| 數位驅動品質管理研討會 | 2026-08-28 | 線上 | https://... | TCHE |

## 注意事項

- 使用 `requests` + `BeautifulSoup`，不依賴瀏覽器（GitHub Actions 環境限制）
- 每個請求之間有 1 秒延遲，避免被網站封鎖
- 若網站結構變更導致解析失敗，會輸出錯誤訊息方便除錯
- IBMI 網站目前無法存取，已停用（可在 `SeminarScraper/config.py` 中重新啟用）
- IFPMA 僅顯示歷史活動，預設停用（可在 `SeminarScraper/config.py` 中重新啟用）
- PhRMA Foundation 無活動內容，未實作
