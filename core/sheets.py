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


def is_quota_error(exc: BaseException) -> bool:
    """Google Sheets 的配額錯誤：HTTP 429，或 403 且內容為 rateLimit / RATE_LIMIT。"""
    status = getattr(getattr(exc, "resp", None), "status", None)
    if status == 429:
        return True
    return status == 403 and "rate" in str(exc).lower()


class SheetsClient:
    """Google Sheets v4 的薄封裝。

    Google 預設每分鐘每位使用者 60 次讀取、60 次寫入，所以：
    - 讀、寫各自限速（預設相隔 1.1 秒、1.0 秒），避免一開始就撞上配額；
    - 仍遇到 429 時，依「分鐘視窗」退避重試（20、40、60、80 秒），不是幾百毫秒就放棄；
    - 提供批次讀、批次寫，讓一個 API 呼叫處理多個範圍。
    """

    def __init__(
        self,
        credentials: Any = None,
        *,
        write_delay: float = 1.0,
        read_delay: float = 1.1,
        num_retries: int = 3,
        quota_retries: int = 4,
        quota_backoff: float = 20.0,
        service: Any = None,
        sleep=time.sleep,
        clock=time.monotonic,
    ):
        if service is None:
            from googleapiclient.discovery import build

            service = build(
                "sheets", "v4",
                credentials=credentials or load_credentials(),
                cache_discovery=False,
            )
        self._svc = service
        self._delay = {"read": read_delay, "write": write_delay}
        self._last = {"read": float("-inf"), "write": float("-inf")}
        self._retries = num_retries
        self._quota_retries = quota_retries
        self._quota_backoff = quota_backoff
        self._sleep = sleep
        self._clock = clock

    # --- 內部 ---
    def _values(self):
        return self._svc.spreadsheets().values()

    def _throttle(self, kind: str) -> None:
        wait = self._last[kind] + self._delay[kind] - self._clock()
        if wait > 0:
            self._sleep(wait)
        self._last[kind] = self._clock()

    def _execute(self, make_request, kind: str):
        """限速後執行；遇到配額錯誤就等待後重試，其他錯誤直接拋出。"""
        for attempt in range(self._quota_retries + 1):
            self._throttle(kind)
            try:
                return make_request().execute(num_retries=self._retries)
            except Exception as exc:  # noqa: BLE001
                if not is_quota_error(exc) or attempt == self._quota_retries:
                    raise
                delay = self._quota_backoff * (attempt + 1)
                log.warning("Google Sheets 配額限制（%s），%.0f 秒後重試（第 %d/%d 次）",
                            kind, delay, attempt + 1, self._quota_retries)
                self._sleep(delay)

    # --- 讀 ---
    def get_values(self, spreadsheet_id: str, range_: str) -> list[list[Any]]:
        res = self._execute(
            lambda: self._values().get(spreadsheetId=spreadsheet_id, range=range_), "read")
        return res.get("values", [])

    def batch_get_values(
        self, spreadsheet_id: str, ranges: list[str], *, chunk: int = 100
    ) -> list[list[list[Any]]]:
        """一次讀取同一份試算表的多個範圍（一個 API 呼叫）；依 ranges 順序回傳各範圍的值。"""
        out: list[list[list[Any]]] = []
        for i in range(0, len(ranges), chunk):
            part = ranges[i:i + chunk]
            res = self._execute(
                lambda part=part: self._values().batchGet(spreadsheetId=spreadsheet_id, ranges=part), "read")
            out.extend(vr.get("values", []) for vr in res.get("valueRanges", []))
        return out

    def list_sheets(self, spreadsheet_id: str) -> list[dict[str, Any]]:
        """回傳 [{"title": ..., "sheetId": ...}, ...]。"""
        res = self._execute(
            lambda: self._svc.spreadsheets().get(
                spreadsheetId=spreadsheet_id, fields="sheets.properties(sheetId,title)"), "read")
        return [s["properties"] for s in res.get("sheets", [])]

    # --- 寫 ---
    def update_values(self, spreadsheet_id: str, range_: str, values: list[list[Any]]) -> None:
        self._execute(
            lambda: self._values().update(
                spreadsheetId=spreadsheet_id, range=range_,
                valueInputOption="RAW", body={"values": values}), "write")

    def batch_update_values(
        self, spreadsheet_id: str, data: list[tuple[str, list[list[Any]]]], *, chunk: int = 100
    ) -> None:
        """一次寫入多個範圍（一個 API 呼叫），大幅減少寫入配額用量。"""
        for i in range(0, len(data), chunk):
            body = {
                "valueInputOption": "RAW",
                "data": [{"range": r, "values": v} for r, v in data[i:i + chunk]],
            }
            self._execute(
                lambda body=body: self._values().batchUpdate(spreadsheetId=spreadsheet_id, body=body), "write")

    def batch_clear_values(self, spreadsheet_id: str, ranges: list[str], *, chunk: int = 100) -> None:
        for i in range(0, len(ranges), chunk):
            body = {"ranges": ranges[i:i + chunk]}
            self._execute(
                lambda body=body: self._values().batchClear(spreadsheetId=spreadsheet_id, body=body), "write")

    def clear_values(self, spreadsheet_id: str, range_: str) -> None:
        self._execute(
            lambda: self._values().clear(spreadsheetId=spreadsheet_id, range=range_, body={}), "write")

    def add_sheet(
        self, spreadsheet_id: str, title: str, *,
        rows: int = 1000, cols: int = 26, frozen_rows: int = 0,
    ) -> int:
        """新增工作表並回傳 sheetId。事先指定列數／欄數，確保之後的大量寫入不會超出格線範圍。"""
        grid: dict[str, int] = {"rowCount": max(rows, 1), "columnCount": max(cols, 1)}
        if frozen_rows:
            grid["frozenRowCount"] = frozen_rows
        res = self._execute(
            lambda: self._svc.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"addSheet": {"properties": {"title": title, "gridProperties": grid}}}]}),
            "write")
        return res["replies"][0]["addSheet"]["properties"]["sheetId"]

    def delete_sheet(self, spreadsheet_id: str, sheet_id: int) -> None:
        self._execute(
            lambda: self._svc.spreadsheets().batchUpdate(
                spreadsheetId=spreadsheet_id,
                body={"requests": [{"deleteSheet": {"sheetId": sheet_id}}]}),
            "write")
