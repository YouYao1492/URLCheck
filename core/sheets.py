"""Google Sheets 存取層（唯一與 Google API 溝通的地方）。

認證順序：
1. 環境變數 GOOGLE_SERVICE_ACCOUNT_JSON（服務帳號 JSON 字串，GitHub Actions 用）
2. 環境變數 GOOGLE_CREDENTIALS_FILE 指定的檔案，未設定則讀取 ./credentials.json（本機用）
"""
from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
ENV_JSON = "GOOGLE_SERVICE_ACCOUNT_JSON"
ENV_FILE = "GOOGLE_CREDENTIALS_FILE"
DEFAULT_FILE = "credentials.json"


def column_to_letter(index: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA。"""
    if index < 1:
        raise ValueError(f"欄位編號必須 >= 1，收到 {index}")
    letters = ""
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def quote_sheet(name: str) -> str:
    """A1 表示法中的工作表名稱必須加單引號（名稱含空白、中文、單引號時才不會出錯）。"""
    return "'" + name.replace("'", "''") + "'"


def load_credentials():
    from google.oauth2 import service_account

    raw = os.environ.get(ENV_JSON, "").strip()
    if raw:
        try:
            info = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{ENV_JSON} 不是合法的 JSON：{exc}") from exc
        return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)

    path = Path(os.environ.get(ENV_FILE, "").strip() or DEFAULT_FILE)
    if path.is_file():
        return service_account.Credentials.from_service_account_file(str(path), scopes=SCOPES)

    raise RuntimeError(
        f"找不到 Google 憑證：請設定環境變數 {ENV_JSON}，或提供 {path} 檔案"
    )


class SheetsClient:
    """Google Sheets v4 的薄封裝：自動重試 429/5xx，寫入後短暫停頓以避開寫入配額。"""

    def __init__(self, credentials: Any = None, *, write_delay: float = 1.0, num_retries: int = 5):
        from googleapiclient.discovery import build

        self._svc = build(
            "sheets", "v4",
            credentials=credentials or load_credentials(),
            cache_discovery=False,
        )
        self._write_delay = write_delay
        self._retries = num_retries

    # --- 內部 ---
    def _values(self):
        return self._svc.spreadsheets().values()

    def _pause(self) -> None:
        if self._write_delay > 0:
            time.sleep(self._write_delay)

    # --- 讀 ---
    def get_values(self, spreadsheet_id: str, range_: str) -> list[list[Any]]:
        res = self._values().get(
            spreadsheetId=spreadsheet_id, range=range_
        ).execute(num_retries=self._retries)
        return res.get("values", [])

    def list_sheets(self, spreadsheet_id: str) -> list[dict[str, Any]]:
        """回傳 [{"title": ..., "sheetId": ...}, ...]。"""
        res = self._svc.spreadsheets().get(
            spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title)"
        ).execute(num_retries=self._retries)
        return [s["properties"] for s in res.get("sheets", [])]

    # --- 寫 ---
    def update_values(self, spreadsheet_id: str, range_: str, values: list[list[Any]]) -> None:
        self._values().update(
            spreadsheetId=spreadsheet_id,
            range=range_,
            valueInputOption="RAW",
            body={"values": values},
        ).execute(num_retries=self._retries)
        self._pause()

    def batch_update_values(
        self, spreadsheet_id: str, data: list[tuple[str, list[list[Any]]]], *, chunk: int = 100
    ) -> None:
        """一次寫入多個範圍（一個 API 呼叫），大幅減少寫入配額用量。"""
        for i in range(0, len(data), chunk):
            body = {
                "valueInputOption": "RAW",
                "data": [{"range": r, "values": v} for r, v in data[i:i + chunk]],
            }
            self._values().batchUpdate(
                spreadsheetId=spreadsheet_id, body=body
            ).execute(num_retries=self._retries)
            self._pause()

    def batch_clear_values(self, spreadsheet_id: str, ranges: list[str], *, chunk: int = 100) -> None:
        for i in range(0, len(ranges), chunk):
            self._values().batchClear(
                spreadsheetId=spreadsheet_id, body={"ranges": ranges[i:i + chunk]}
            ).execute(num_retries=self._retries)
            self._pause()

    def clear_values(self, spreadsheet_id: str, range_: str) -> None:
        self._values().clear(
            spreadsheetId=spreadsheet_id, range=range_, body={}
        ).execute(num_retries=self._retries)
        self._pause()

    def add_sheet(
        self, spreadsheet_id: str, title: str, *,
        rows: int = 1000, cols: int = 26, frozen_rows: int = 0,
    ) -> int:
        """新增工作表並回傳 sheetId。事先指定列數／欄數，確保之後的大量寫入不會超出格線範圍。"""
        grid: dict[str, int] = {"rowCount": max(rows, 1), "columnCount": max(cols, 1)}
        if frozen_rows:
            grid["frozenRowCount"] = frozen_rows
        res = self._svc.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"addSheet": {"properties": {"title": title, "gridProperties": grid}}}]},
        ).execute(num_retries=self._retries)
        self._pause()
        return res["replies"][0]["addSheet"]["properties"]["sheetId"]

    def delete_sheet(self, spreadsheet_id: str, sheet_id: int) -> None:
        self._svc.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"deleteSheet": {"sheetId": sheet_id}}]},
        ).execute(num_retries=self._retries)
        self._pause()
