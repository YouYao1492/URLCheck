"""主流程：抓取所有來源 → 合併（失敗的來源保留舊資料）→ 寫入 Google Sheets。"""
from __future__ import annotations

import asyncio
import importlib
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Awaitable, Callable
from zoneinfo import ZoneInfo

import httpx

from core.browser import BrowserOptions, BrowserPool
from core.http_client import build_client
from core.sheets import SheetsClient
from core.summary import append_step_summary

from .config import SITES, Settings
from .models import Seminar
from .output import write_outputs
from .schema import is_overdue
from .sheet import read_previous, write_table
from .sites.base import Fetcher, SourceError

log = logging.getLogger("SeminarScraper")


@dataclass
class SiteSpec:
    key: str
    name: str
    organizer: str
    url: str
    scrape: Callable[[Fetcher, str], Awaitable[list[Seminar]]]
    fetch: str = "auto"               # http | auto | browser
    wait_for: str | None = None       # 瀏覽器模式：等待此 selector 出現
    scroll: bool = False              # 瀏覽器模式：捲動頁面以載入延遲內容


@dataclass
class SourceResult:
    site: SiteSpec
    status: str                       # ok | failed
    seminars: list[Seminar] = field(default_factory=list)
    message: str = ""
    retained: int = 0                 # 失敗時從舊資料保留的筆數
    mode: str = ""                    # 實際成功的抓取方式：http | browser


def load_sites(config: dict[str, dict] | None = None, include_experimental: bool = False) -> list[SiteSpec]:
    sites = []
    for key, cfg in (config or SITES).items():
        if not cfg.get("enabled", True):
            log.info("略過已停用的來源：%s", cfg["name"])
            continue
        if cfg.get("experimental") and not include_experimental:
            log.info("略過尚未驗證的來源：%s（設定 SCRAPER_EXPERIMENTAL=true 可納入）", cfg["name"])
            continue
        module = importlib.import_module(f"SeminarScraper.sites.{key}")
        sites.append(SiteSpec(
            key, cfg["name"], cfg.get("organizer", ""), cfg["url"], module.scrape,
            fetch=cfg.get("fetch", "auto"), wait_for=cfg.get("wait_for"), scroll=cfg.get("scroll", False),
        ))
    return sites


def _oneline(text: object, limit: int = 300) -> str:
    """失敗訊息壓成單行並截短：多行訊息（如瀏覽器的 Call log）會弄壞 Markdown 表格與 JSON 閱讀。"""
    flat = re.sub(r"\s+", " ", str(text)).strip()
    return flat[:limit] + ("…" if len(flat) > limit else "")


async def _scrape_site(site: SiteSpec, fetcher: Fetcher, browser_available: bool) -> SourceResult:
    """依來源設定嘗試抓取：auto = 先 HTTP，失敗或解析出 0 筆再改用瀏覽器。"""
    if site.fetch == "http":
        modes = ["http"]
    elif site.fetch == "browser":
        modes = ["browser"]
    else:
        modes = ["http"] + (["browser"] if browser_available else [])

    notes: list[str] = []
    empty_mode: str | None = None          # 某模式成功但 0 筆（可能是真的沒有活動）
    for mode in modes:
        f = fetcher.with_mode(mode, wait_selector=site.wait_for, scroll=site.scroll)
        f.label = site.key
        try:
            items = await site.scrape(f, site.url)
        except SourceError as exc:
            notes.append(f"{mode}：{_oneline(exc)}")
            log.warning("[%s] %s 模式失敗：%s", site.name, mode, exc)
            continue
        except Exception as exc:  # noqa: BLE001
            log.exception("[%s] %s 模式發生未預期的錯誤", site.name, mode)
            notes.append(f"{mode}：未預期的錯誤 {type(exc).__name__}: {_oneline(exc)}")
            continue
        if items:
            if notes:
                notes.append(f"→ 改用 {mode} 成功")
            log.info("[%s] 取得 %d 筆（%s）", site.name, len(items), mode)
            return SourceResult(site, "ok", items, message=" ".join(notes), mode=mode)
        notes.append(f"{mode}：解析出 0 筆")
        empty_mode = empty_mode or mode

    if empty_mode:      # 沒有任何模式拿到資料，但至少有一種是「頁面正常、只是沒有活動」
        log.info("[%s] 0 筆", site.name)
        return SourceResult(site, "ok", [], message=" ".join(notes) if len(notes) > 1 else "", mode=empty_mode)
    return SourceResult(site, "failed", message="；".join(notes))


async def scrape_all(
    sites: list[SiteSpec],
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
    browser=None,
    today: date | None = None,
) -> list[SourceResult]:
    """抓取所有來源。browser 可注入（測試用）；未提供時依 settings 建立 Playwright 瀏覽器（用到才啟動）。"""
    if browser is None and settings.browser_enabled:
        browser = BrowserPool(BrowserOptions(
            timeout=settings.browser_timeout, concurrency=settings.browser_concurrency,
            challenge_wait=settings.challenge_wait, verify_ssl=settings.verify_ssl,
            timezone=settings.timezone,
        ))
    elif not settings.browser_enabled:
        browser = None

    try:
        async with build_client(
            timeout=settings.timeout, verify=settings.verify_ssl, transport=transport
        ) as client:
            fetcher = Fetcher(client, settings, browser=browser, today=today)
            return list(await asyncio.gather(
                *(_scrape_site(s, fetcher, browser is not None) for s in sites)))
    finally:
        if browser is not None:
            await browser.close()


def _sort_key(s: Seminar, today: date) -> tuple[int, int]:
    if s.start is None:
        return (0, date.max.toordinal())            # 沒有日期：放在未逾期區塊的最後
    if is_overdue(s, today):
        return (1, -s.start.toordinal())            # 已逾期：新的在前
    return (0, s.start.toordinal())                 # 未逾期：近的在前


def assemble(
    results: list[SourceResult], previous: list[Seminar], today: date, keep_past_days: int = 30
) -> list[Seminar]:
    """合併各來源的新資料；抓取失敗的來源沿用試算表上尚未逾期的舊資料。"""
    # 「回傳 0 筆」但試算表原本有資料 → 視為抓取失敗（疑似改版或被擋），不要把資料清空
    prev_counts = Counter(p.source for p in previous)
    for r in results:
        if r.status == "ok" and not r.seminars and prev_counts[r.site.name]:
            r.status = "failed"
            r.message = f"回傳 0 筆，但試算表上次有 {prev_counts[r.site.name]} 筆，疑似網站改版或被擋"
            log.error("[%s] %s", r.site.name, r.message)

    merged: list[Seminar] = []
    seen: set[tuple] = set()
    for r in results:
        if r.status != "ok":
            continue
        for s in r.seminars:
            last = s.end or s.start
            if last is not None and last < today - timedelta(days=keep_past_days):
                continue                          # 結束太久了，不寫入
            s.source = r.site.name
            s.organizer = (s.organizer.replace("本會", r.site.organizer) if r.site.organizer else s.organizer) or r.site.organizer
            key = (s.source, s.title.casefold(), s.start, s.link if s.start is None else "")
            if key in seen:
                continue
            seen.add(key)
            merged.append(s)

    failed = {r.site.name: r for r in results if r.status == "failed"}
    for p in previous:
        r = failed.get(p.source)
        if r is not None and is_overdue(p, today) is not True:
            merged.append(p)
            r.retained += 1

    merged.sort(key=lambda s: _sort_key(s, today))
    return merged


def _write_summary(results: list[SourceResult], total: int, dry: bool = False) -> None:
    lines = ["## SeminarScraper 結果" + ("（試跑，未寫入試算表）" if dry else ""), "", "| 來源 | 狀態 | 方式 | 筆數 | 說明 |", "|---|---|---|---|---|"]
    for r in results:
        status = "✅ 成功" if r.status == "ok" else "❌ 失敗"
        count = len(r.seminars) if r.status == "ok" else f"沿用舊資料 {r.retained}"
        lines.append(f"| {r.site.name} | {status} | {r.mode or '-'} | {count} | {r.message.replace('|', '／')} |")
    lines += ["", f"{'試跑' if dry else '寫入'}總筆數：{total}",
              "", "完整結果（seminars.csv、sources.json）與各頁面快照請見本次執行的 Artifacts。"]
    append_step_summary(lines)


def run(
    settings: Settings,
    sheets,
    *,
    sites: list[SiteSpec] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    browser=None,
    today: date | None = None,
) -> int:
    """回傳 exit code：0 正常；1 表示有來源失敗（可關閉）、或無法安全寫入。"""
    dry = settings.dry_run
    if not dry and not settings.spreadsheet_id:
        raise ValueError("未設定 SPREADSHEET_ID")
    today = today or datetime.now(ZoneInfo(settings.timezone)).date()
    sites = sites if sites is not None else load_sites(include_experimental=settings.experimental)

    if dry:
        previous = []
        log.info("【試跑模式】只抓取並輸出檔案，不會讀寫 Google Sheets；啟用 %d 個來源", len(sites))
    else:
        try:
            previous = read_previous(sheets, settings)
        except Exception as exc:  # noqa: BLE001
            log.error("無法讀取現有資料（工作表名稱是否正確？）：%s。為避免覆蓋資料而中止。", exc)
            return 1
        log.info("試算表現有 %d 筆；本次啟用 %d 個來源", len(previous), len(sites))

    results = asyncio.run(scrape_all(sites, settings, transport, browser, today))
    merged = assemble(results, previous, today, settings.keep_past_days)
    write_outputs(settings.output_dir, merged, results, settings.keywords, today)

    if not any(r.status == "ok" for r in results):
        log.error("所有來源都失敗，不更新試算表")
        _write_summary(results, 0, dry)
        return 1

    exit_code = 0
    if dry:
        log.info("【試跑模式】共 %d 筆（未寫入試算表）", len(merged))
    elif merged:
        try:
            write_table(sheets, settings, merged, today)
            log.info("已寫入 %d 筆至「%s」", len(merged), settings.sheet_name)
        except Exception:  # noqa: BLE001
            log.exception("寫入試算表失敗")
            exit_code = 1
    else:
        log.warning("沒有任何資料，略過寫入")

    _write_summary(results, len(merged), dry)
    failed = [r for r in results if r.status == "failed"]
    if failed and settings.fail_on_source_error:
        log.error("有 %d 個來源失敗：%s", len(failed), "、".join(r.site.name for r in failed))
        exit_code = 1
    return exit_code


def main(argv: list[str] | None = None) -> int:
    import argparse
    import dataclasses

    parser = argparse.ArgumentParser(prog="python -m SeminarScraper")
    parser.add_argument("--dry-run", action="store_true", help="只抓取並輸出檔案，不讀寫 Google Sheets")
    parser.add_argument("--experimental", action="store_true", help="納入尚未驗證的來源")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    for noisy in ("httpx", "httpcore", "googleapiclient.discovery_cache"):
        logging.getLogger(noisy).setLevel(logging.WARNING)      # 每個請求一行 INFO 會把 log 洗版
    try:
        settings = Settings.from_env()
        overrides = {k: True for k, v in (("dry_run", args.dry_run), ("experimental", args.experimental)) if v}
        settings = dataclasses.replace(settings, **overrides)
        sheets = None if settings.dry_run else SheetsClient(write_delay=settings.write_delay)
        return run(settings, sheets)
    except Exception:  # noqa: BLE001
        log.exception("SeminarScraper 執行失敗")
        return 1
