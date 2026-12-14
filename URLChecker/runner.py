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

from .checker import DEAD, OK, UNCERTAIN, check_urls, is_whitelisted, normalize_url_ex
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
    existing: list[str] = field(default_factory=list)      # 結果欄目前的內容（用來判斷是否需要寫入）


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


def _entries_from_rows(rows: list[list], whitelist: list[str]) -> list[Entry]:
    entries = []
    for offset, row in enumerate(rows):
        raw = _cell(row, 0)
        entry = Entry(row_num=offset + 2, raw=raw, kind="blank")
        if raw:
            normalized, reason = normalize_url_ex(raw)
            candidate = normalized or raw.lower()
            if is_whitelisted(candidate.lower(), whitelist):
                entry.kind, entry.url = "whitelist", candidate
            elif normalized is None:
                entry.kind, entry.detail = "invalid", reason
            else:
                entry.kind, entry.url = "check", normalized
        entries.append(entry)
    return entries


def _ranges(spec: TargetSpec) -> tuple[str, str]:
    q = quote_sheet(spec.sheet_name)
    url_col, out_col = column_to_letter(spec.url_col), column_to_letter(spec.out_col)
    return f"{q}!{url_col}2:{url_col}", f"{q}!{out_col}2:{out_col}"


def _make_target(spec: TargetSpec, url_rows: list[list], out_rows: list[list], whitelist: list[str]) -> Target:
    return Target(spec, _entries_from_rows(url_rows, whitelist), [_cell(r, 0) for r in out_rows])


def read_targets(sheets, specs: list[TargetSpec], whitelist: list[str], records: list[Record]) -> list[Target]:
    """依試算表分組，一次 API 呼叫讀回該試算表所有工作表的「網址欄」與「目前的結果欄」。

    讀取配額是每分鐘 60 次，151 個工作表若逐一讀取會超限；分組後呼叫次數 = 試算表數量。
    批次失敗（例如其中一個工作表名稱不存在）時，退回逐一讀取，才能找出是哪一個出問題。
    """
    groups: dict[str, list[TargetSpec]] = {}
    for spec in specs:
        groups.setdefault(spec.spreadsheet_id, []).append(spec)

    targets: list[Target] = []

    def fail(spec: TargetSpec, exc: Exception) -> None:
        log.error("讀取 %s / %s 失敗：%s", spec.spreadsheet_id, spec.sheet_name, exc)
        records.append(Record("error", spec.spreadsheet_id, spec.sheet_name, "-", "-", f"讀取失敗：{exc}"))

    for sid, group in groups.items():
        try:
            values = sheets.batch_get_values(sid, [r for spec in group for r in _ranges(spec)])
            for spec, url_rows, out_rows in zip(group, values[0::2], values[1::2]):
                targets.append(_make_target(spec, url_rows, out_rows, whitelist))
            continue
        except Exception as exc:  # noqa: BLE001
            if len(group) == 1:
                fail(group[0], exc)
                continue
            log.warning("批次讀取試算表 %s 失敗（%s），改為逐一讀取以找出問題工作表", sid, exc)
        for spec in group:
            try:
                url_rows, out_rows = sheets.batch_get_values(sid, list(_ranges(spec)))
                targets.append(_make_target(spec, url_rows, out_rows, whitelist))
            except Exception as exc:  # noqa: BLE001
                fail(spec, exc)
    return targets


def plan_write(target: Target) -> tuple[str, list[list[str]]] | None:
    """計算要寫入的內容；結果欄已經是一樣的內容時回傳 None（不寫入，節省配額與時間）。

    若上次留下的狀態比這次的網址列還多，多出來的尾巴會在同一次寫入中以空白覆蓋。
    網址欄一個都讀不到（n = 0）時不動結果欄，避免欄位設定錯誤時把整欄狀態清空。
    """
    n = len(target.entries)
    if n == 0:
        return None
    existing = target.existing
    desired = [e.label for e in target.entries]
    unchanged = (all((existing[i] if i < len(existing) else "") == desired[i] for i in range(n))
                 and not any(existing[n:]))
    if unchanged:
        return None
    total = max(n, len(existing))
    spec = target.spec
    col = column_to_letter(spec.out_col)
    rows = [[desired[i] if i < n else ""] for i in range(total)]
    return f"{quote_sheet(spec.sheet_name)}!{col}2:{col}{total + 1}", rows


def write_all(sheets, targets: list[Target], records: list[Record]) -> tuple[bool, dict[str, int]]:
    """只寫入有變動的工作表；依試算表分組，一次 API 呼叫寫入該試算表所有變動的結果欄。

    批次失敗時退回逐一寫入，才能找出是哪一個工作表出問題。回傳 (是否全部成功, 統計)。
    """
    stats = {"written": 0, "unchanged": 0}
    plans: dict[str, list[tuple[Target, str, list[list[str]]]]] = {}
    for t in targets:
        plan = plan_write(t)
        if plan is None:
            stats["unchanged"] += 1
        else:
            plans.setdefault(t.spec.spreadsheet_id, []).append((t, *plan))

    ok = True
    for sid, group in plans.items():
        try:
            sheets.batch_update_values(sid, [(rng, rows) for _, rng, rows in group])
            stats["written"] += len(group)
            continue
        except Exception as exc:  # noqa: BLE001
            if len(group) > 1:
                log.warning("批次寫入試算表 %s 失敗（%s），改為逐一寫入以找出問題工作表", sid, exc)
        for t, rng, rows in group:
            try:
                sheets.update_values(sid, rng, rows)
                stats["written"] += 1
            except Exception as exc:  # noqa: BLE001
                ok = False
                log.error("寫回 %s / %s 失敗：%s", sid, t.spec.sheet_name, exc)
                records.append(Record("error", sid, t.spec.sheet_name, "-", "-", f"寫回失敗：{exc}"))
    return ok, stats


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
    targets = read_targets(sheets, specs, whitelist, records)
    if any(r.category == "error" for r in records):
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
                e.category, e.label = "invalid", labels.invalid
            else:
                result = results[e.url]
                e.category, e.label = verdict_map[result.verdict]
                e.detail = result.reason
            records.append(
                Record(e.category, t.spec.spreadsheet_id, t.spec.sheet_name, e.row_num,
                       e.url or e.raw, e.detail)
            )

    # 4) 寫回
    log.info("開始寫回結果（共 %d 個工作表，只寫入有變動的）", len(targets))
    ok, write_stats = write_all(sheets, targets, records)
    if not ok:
        exit_code = 1
    log.info("寫回完成：更新 %d 個工作表、無變動略過 %d 個", write_stats["written"], write_stats["unchanged"])

    # 5) 日誌
    duration = time.monotonic() - started
    try:
        write_log_sheet(sheets, settings, records, now, duration, write_stats)
    except Exception:  # noqa: BLE001
        log.exception("寫入日誌工作表失敗")
        exit_code = 1
    write_step_summary(records, duration)

    errors = [r for r in records if r.category == "error"]
    if errors:
        log.error("有 %d 個工作表處理失敗（所以 exit code 為 1）：", len(errors))
        for r in errors:
            log.error("  - %s / %s：%s", r.spreadsheet_id, r.sheet_name, r.detail)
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
    for noisy in ("httpx", "httpcore", "googleapiclient.discovery_cache"):
        logging.getLogger(noisy).setLevel(logging.WARNING)      # 每個請求一行 INFO 會把 log 洗版
    try:
        settings = Settings.from_env()
        sheets = SheetsClient(write_delay=settings.write_delay, read_delay=settings.read_delay)
        return run(settings, sheets)
    except Exception:  # noqa: BLE001
        log.exception("URLChecker 執行失敗")
        return 1
