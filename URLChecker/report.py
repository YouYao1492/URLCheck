"""日誌工作表與 GitHub Actions 摘要。"""
from __future__ import annotations

import logging
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from core.sheets import quote_sheet
from core.summary import append_step_summary

from .config import Settings

log = logging.getLogger(__name__)

LOG_SHEET_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}-\d{2}:\d{2}$")
LOG_SHEET_FORMAT = "%Y-%m-%d-%H:%M"

# category: ok | whitelist | dead | uncertain | invalid | error


@dataclass
class Record:
    category: str
    spreadsheet_id: str
    sheet_name: str
    row: int | str
    url: str = ""
    detail: str = ""


def _counts(records: list[Record]) -> Counter:
    return Counter(r.category for r in records)


def build_log_rows(
    records: list[Record], now: datetime, duration: float, *, log_success: bool = True,
    write_stats: dict[str, int] | None = None,
) -> list[list]:
    c = _counts(records)
    checked = c["ok"] + c["dead"] + c["uncertain"]
    rows: list[list] = [
        ["檢查日期", now.strftime("%Y-%m-%d")],
        ["檢查時間", now.strftime("%H:%M:%S")],
        ["花費秒數", round(duration, 1)],
        ["總網址數量", checked + c["whitelist"] + c["invalid"]],
        ["實際連線檢查", checked],
        ["白名單略過", c["whitelist"]],
        ["成功數量（含白名單）", c["ok"] + c["whitelist"]],
        ["失效數量", c["dead"]],
        ["待確認數量", c["uncertain"]],
        ["網址格式錯誤", c["invalid"]],
        ["工作表處理錯誤", c["error"]],
    ]
    if write_stats:
        rows += [["更新的工作表", write_stats.get("written", 0)], ["無變動略過", write_stats.get("unchanged", 0)]]
    rows.append([""])

    sections = [
        (("dead",), "❌ 失效", "原因"),
        (("uncertain",), "❓ 待確認", "原因"),
        (("error",), "🛑 工作表處理錯誤", "錯誤訊息"),
        (("invalid",), "⚠️ 網址格式錯誤", "說明"),
    ]
    if log_success:
        sections.append((("ok", "whitelist"), "✅ 成功", "說明"))

    for categories, title, detail_header in sections:
        items = [r for r in records if r.category in categories]
        if not items:
            continue
        rows.append([title, "試算表 ID", "工作表名稱", "行號", "URL", detail_header])
        for r in items:
            detail = r.detail or ("白名單" if r.category == "whitelist" else "")
            rows.append(["", r.spreadsheet_id, r.sheet_name, r.row, r.url, detail])
        rows.append([""])
    return rows


def write_log_sheet(
    sheets, settings: Settings, records: list[Record], now: datetime, duration: float,
    write_stats: dict[str, int] | None = None,
) -> str:
    """在主控試算表新增日誌工作表（名稱 YYYY-MM-DD-HH:mm），回傳工作表名稱。"""
    spreadsheet_id = settings.config_spreadsheet_id
    title = now.strftime(LOG_SHEET_FORMAT)

    for existing in sheets.list_sheets(spreadsheet_id):
        if existing["title"] == title:      # 同一分鐘重跑：覆蓋舊的
            sheets.delete_sheet(spreadsheet_id, existing["sheetId"])

    rows = build_log_rows(records, now, duration, log_success=settings.log_success, write_stats=write_stats)
    sheets.add_sheet(spreadsheet_id, title, rows=len(rows) + 10, cols=8, frozen_rows=1)
    sheets.update_values(spreadsheet_id, f"{quote_sheet(title)}!A1", rows)
    log.info("已建立日誌工作表 %s（%d 列）", title, len(rows))

    if settings.log_keep > 0:
        prune_old_logs(sheets, spreadsheet_id, settings.log_keep)
    return title


def prune_old_logs(sheets, spreadsheet_id: str, keep: int) -> None:
    logs = sorted(
        (s for s in sheets.list_sheets(spreadsheet_id) if LOG_SHEET_PATTERN.match(s["title"])),
        key=lambda s: s["title"],
        reverse=True,
    )
    for old in logs[keep:]:
        sheets.delete_sheet(spreadsheet_id, old["sheetId"])
        log.info("已刪除舊日誌工作表 %s", old["title"])


def write_step_summary(records: list[Record], duration: float) -> None:
    """在 GitHub Actions 的執行摘要頁顯示結果（非 Actions 環境不做事）。"""
    c = _counts(records)
    lines = [
        "## URLChecker 結果",
        "",
        "| 項目 | 數量 |",
        "|---|---|",
        f"| 成功（含白名單） | {c['ok'] + c['whitelist']} |",
        f"| 失效 | {c['dead']} |",
        f"| 待確認 | {c['uncertain']} |",
        f"| 格式錯誤 | {c['invalid']} |",
        f"| 工作表處理錯誤 | {c['error']} |",
        f"| 花費秒數 | {duration:.1f} |",
        "",
    ]
    errors = [r for r in records if r.category == "error"]
    if errors:
        lines += ["### 🛑 工作表處理錯誤", ""]
        lines += [f"- `{r.spreadsheet_id}` / {r.sheet_name}：{r.detail}" for r in errors]
        lines.append("")
    reasons = Counter(r.detail for r in records if r.category == "invalid")
    if reasons:
        lines += ["### ⚠️ 網址格式錯誤原因統計", ""]
        lines += [f"- {reason or '（無說明）'}：{n} 筆" for reason, n in reasons.most_common()]
        lines.append("")
    dead = [r for r in records if r.category == "dead"][:20]
    if dead:
        lines += ["### 失效網址（前 20 筆）", ""]
        lines += [f"- {r.sheet_name} 第 {r.row} 列：{r.url}（{r.detail}）" for r in dead]
    append_step_summary(lines)
