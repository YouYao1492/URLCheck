"""主流程：讀配置 → 讀各工作表網址 → 並行檢查 → 寫回狀態 → 寫日誌。"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from core.sheets import SheetsClient, column_to_letter, quote_sheet

from .checker import DEAD, OK, UNCERTAIN, check_urls, is_whitelisted, normalize_url
from .config import Settings
from .report import Record, write_log_sheet, write_step_summary

log = logging.getLogger("URLChecker")


@dataclass
class TargetSpec:
    spreadsheet_id: str
    sheet_name: str
    url_col: int   # 1-based
    out_col: int   # 1-based


@dataclass
class Entry:
    row_num: int
    raw: str
    kind: str          # blank | whitelist | invalid | check
    url: str = ""      # 正規化後的網址
    label: str = ""
    detail: str = ""
    category: str = ""


@dataclass
class Target:
    spec: TargetSpec
    entries: list[Entry] = field(default_factory=list)


def _cell(row: list, index: int) -> str:
    return str(row[index]).strip() if index < len(row) and row[index] is not None else ""


def _to_int(value: str) -> int | None:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 1 else None


def load_whitelist(sheets, settings: Settings) -> list[str]:
    try:
        rows = sheets.get_values(
            settings.config_spreadsheet_id, f"{quote_sheet(settings.whitelist_sheet_name)}!A:A"
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("讀取白名單失敗，視為空白名單：%s", exc)
        return []
    return [_cell(r, 0).lower() for r in rows if _cell(r, 0)]


def load_specs(sheets, settings: Settings) -> list[TargetSpec]:
    """配置表欄位：B=試算表 ID、C=工作表名稱、D=網址欄編號、E=結果欄編號（皆從 1 起算）。"""
    rows = sheets.get_values(
        settings.config_spreadsheet_id, f"{quote_sheet(settings.config_sheet_name)}!A2:F"
    )
    specs: list[TargetSpec] = []
    for i, row in enumerate(rows, start=2):
        spreadsheet_id, sheet_name = _cell(row, 1), _cell(row, 2)
        url_col, out_col = _to_int(_cell(row, 3)), _to_int(_cell(row, 4))
        if not spreadsheet_id or not sheet_name or url_col is None or out_col is None:
            if any(_cell(row, k) for k in range(len(row))):
                log.warning("配置表第 %d 列資料不完整，已略過：%s", i, row)
            continue
        if url_col == out_col:
            log.warning("配置表第 %d 列網址欄與結果欄相同，已略過", i)
            continue
        specs.append(TargetSpec(spreadsheet_id, sheet_name, url_col, out_col))
    return specs


def read_target(sheets, spec: TargetSpec, whitelist: list[str]) -> Target:
    col = column_to_letter(spec.url_col)
    rows = sheets.get_values(spec.spreadsheet_id, f"{quote_sheet(spec.sheet_name)}!{col}2:{col}")
    target = Target(spec)
    for offset, row in enumerate(rows):
        raw = _cell(row, 0)
        entry = Entry(row_num=offset + 2, raw=raw, kind="blank")
        if raw:
            normalized = normalize_url(raw)
            candidate = normalized or raw.lower()
            if is_whitelisted(candidate.lower(), whitelist):
                entry.kind, entry.url = "whitelist", candidate
            elif normalized is None:
                entry.kind = "invalid"
            else:
                entry.kind, entry.url = "check", normalized
        target.entries.append(entry)
    return target


def write_back(sheets, target: Target) -> None:
    spec = target.spec
    n = len(target.entries)
    if n == 0:
        return
    col = column_to_letter(spec.out_col)
    q = quote_sheet(spec.sheet_name)
    sheets.update_values(
        spec.spreadsheet_id, f"{q}!{col}2:{col}{n + 1}", [[e.label] for e in target.entries]
    )
    try:  # 清掉上次留下、但現在已不存在的列
        sheets.clear_values(spec.spreadsheet_id, f"{q}!{col}{n + 2}:{col}")
    except Exception as exc:  # noqa: BLE001 - 超出格線範圍時會失敗，無害
        log.debug("清除多餘狀態列時略過：%s", exc)


def run(
    settings: Settings,
    sheets,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    now: datetime | None = None,
) -> int:
    """執行完整流程，回傳 exit code（0 正常；1 表示有工作表處理失敗或日誌寫入失敗）。"""
    started = time.monotonic()
    now = now or datetime.now(ZoneInfo(settings.timezone))
    labels = settings.labels
    records: list[Record] = []
    exit_code = 0

    whitelist = load_whitelist(sheets, settings)
    specs = load_specs(sheets, settings)
    log.info("白名單 %d 筆、待處理工作表 %d 個", len(whitelist), len(specs))

    # 1) 讀取
    targets: list[Target] = []
    for spec in specs:
        try:
            targets.append(read_target(sheets, spec, whitelist))
        except Exception as exc:  # noqa: BLE001
            log.error("讀取 %s / %s 失敗：%s", spec.spreadsheet_id, spec.sheet_name, exc)
            records.append(Record("error", spec.spreadsheet_id, spec.sheet_name, "-", "-", f"讀取失敗：{exc}"))
            exit_code = 1

    # 2) 檢查（所有工作表的網址一起去重、一起並行）
    urls = [e.url for t in targets for e in t.entries if e.kind == "check"]
    log.info("共 %d 個網址（去重後 %d 個）需要連線檢查", len(urls), len(set(urls)))
    results = asyncio.run(check_urls(urls, settings, transport=transport))

    # 3) 套用結果
    verdict_map = {
        OK: ("ok", labels.ok),
        DEAD: ("dead", labels.dead),
        UNCERTAIN: ("uncertain", labels.uncertain),
    }
    for t in targets:
        for e in t.entries:
            if e.kind == "blank":
                e.label = ""
                continue
            if e.kind == "whitelist":
                e.category, e.label = "whitelist", labels.ok
            elif e.kind == "invalid":
                e.category, e.label, e.detail = "invalid", labels.invalid, "不是有效的 http(s) 網址"
            else:
                result = results[e.url]
                e.category, e.label = verdict_map[result.verdict]
                e.detail = result.reason
            records.append(
                Record(e.category, t.spec.spreadsheet_id, t.spec.sheet_name, e.row_num,
                       e.url or e.raw, e.detail)
            )

    # 4) 寫回
    for t in targets:
        try:
            write_back(sheets, t)
        except Exception as exc:  # noqa: BLE001
            log.error("寫回 %s / %s 失敗：%s", t.spec.spreadsheet_id, t.spec.sheet_name, exc)
            records.append(Record("error", t.spec.spreadsheet_id, t.spec.sheet_name, "-", "-", f"寫回失敗：{exc}"))
            exit_code = 1

    # 5) 日誌
    duration = time.monotonic() - started
    try:
        write_log_sheet(sheets, settings, records, now, duration)
    except Exception:  # noqa: BLE001
        log.exception("寫入日誌工作表失敗")
        exit_code = 1
    write_step_summary(records, duration)

    log.info(
        "完成：成功 %d、失效 %d、待確認 %d、格式錯誤 %d（%.1f 秒）",
        sum(r.category in ("ok", "whitelist") for r in records),
        sum(r.category == "dead" for r in records),
        sum(r.category == "uncertain" for r in records),
        sum(r.category == "invalid" for r in records),
        duration,
    )
    return exit_code


def main() -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        settings = Settings.from_env()
        sheets = SheetsClient(write_delay=settings.write_delay)
        return run(settings, sheets)
    except Exception:  # noqa: BLE001
        log.exception("URLChecker 執行失敗")
        return 1
