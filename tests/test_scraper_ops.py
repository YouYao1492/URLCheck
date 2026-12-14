"""營運功能：試跑模式、CSV/JSON 輸出、頁面快照、未驗證來源開關、命令列參數。"""
import csv
import json
from datetime import date

import SeminarScraper.runner as runner_module
from SeminarScraper.config import Settings
from SeminarScraper.runner import load_sites, run
from SeminarScraper.schema import HEADERS
from tests.helpers import constant_transport
from tests.test_scraper_runner import DCB, TCHE, TODAY, TRANSPORT


def dry_settings(tmp_path, **kw):
    base = dict(dry_run=True, output_dir=str(tmp_path / "out"), request_delay=0.0, retry_backoff=0.0,
                max_retries=0, browser_enabled=False)
    base.update(kw)
    return Settings(**base)


def test_dry_run_needs_no_sheets_and_writes_csv_and_json(tmp_path):
    code = run(dry_settings(tmp_path), None, sites=[TCHE], transport=TRANSPORT, today=TODAY)
    assert code == 0
    with (tmp_path / "out" / "seminars.csv").open(encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == HEADERS and len(rows) == 2 and rows[1][0] == "醫療品質改善實務分享研討會"
    (source,) = json.loads((tmp_path / "out" / "sources.json").read_text(encoding="utf-8"))
    assert source["source"] == "TCHE" and source["status"] == "ok" and source["mode"] == "http" and source["count"] == 1


def test_dry_run_reports_failures_but_still_writes_outputs(tmp_path):
    code = run(dry_settings(tmp_path), None, sites=[TCHE, DCB], transport=TRANSPORT, today=TODAY)
    assert code == 1                                         # 有來源失敗仍會讓 Actions 顯示失敗
    status = {s["source"]: s for s in json.loads((tmp_path / "out" / "sources.json").read_text(encoding="utf-8"))}
    assert status["TCHE"]["status"] == "ok" and status["DCB"]["status"] == "failed" and status["DCB"]["message"]


def test_all_sources_failed_still_writes_sources_json(tmp_path):
    assert run(dry_settings(tmp_path), None, sites=[DCB], transport=TRANSPORT, today=TODAY) == 1
    assert json.loads((tmp_path / "out" / "sources.json").read_text(encoding="utf-8"))[0]["status"] == "failed"


def test_snapshots_keep_every_page_including_blocked_ones(tmp_path):
    snap = tmp_path / "snap"
    run(dry_settings(tmp_path, snapshot_dir=str(snap)), None, sites=[TCHE], transport=TRANSPORT, today=TODAY)
    index = [line.split("\t") for line in (snap / "index.tsv").read_text(encoding="utf-8").splitlines()]
    assert [row[3] for row in index] == ["200", "200"] and "D100011.aspx" in index[1][4]      # 列表 + 詳情
    assert all((snap / row[0]).exists() and row[0].startswith("tche-") for row in index)

    blocked = tmp_path / "snap2"
    run(dry_settings(tmp_path, snapshot_dir=str(blocked), output_dir=""), None, sites=[TCHE],
        transport=constant_transport(403, "<html><title>Access Denied</title></html>"), today=TODAY)
    (row,) = [line.split("\t") for line in (blocked / "index.tsv").read_text(encoding="utf-8").splitlines()]
    assert row[3] == "403" and "Access Denied" in (blocked / row[0]).read_text(encoding="utf-8")   # 被擋的頁面也保存，方便判斷原因


def test_no_snapshot_or_output_by_default(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    run(Settings(dry_run=True, request_delay=0.0, browser_enabled=False), None, sites=[TCHE], transport=TRANSPORT, today=TODAY)
    assert list(tmp_path.iterdir()) == []


def test_experimental_sources_are_opt_in():
    default = {s.key for s in load_sites()}
    assert {"tche", "bmes", "dcb", "taiwanbio", "tmhima", "trpma"} <= default
    assert not default & {"dia_global", "phrma", "ispe", "dia_webinar"}
    assert {"dia_global", "phrma", "ispe", "dia_webinar"} <= {s.key for s in load_sites(include_experimental=True)}


def test_settings_from_env(monkeypatch):
    for k in ("SCRAPER_DRY_RUN", "SCRAPER_EXPERIMENTAL", "SCRAPER_SNAPSHOT_DIR", "SCRAPER_OUTPUT_DIR"):
        monkeypatch.delenv(k, raising=False)
    s = Settings.from_env()
    assert (s.dry_run, s.experimental, s.snapshot_dir, s.output_dir) == (False, False, "", "output")
    monkeypatch.setenv("SCRAPER_DRY_RUN", "true")
    monkeypatch.setenv("SCRAPER_EXPERIMENTAL", "")            # Actions 排程觸發時 inputs 是空字串，視為未設定
    monkeypatch.setenv("SCRAPER_SNAPSHOT_DIR", "snapshots")
    s = Settings.from_env()
    assert s.dry_run and not s.experimental and s.snapshot_dir == "snapshots"


def test_cli_flags(monkeypatch):
    captured = {}
    monkeypatch.setattr(runner_module, "run", lambda settings, sheets, **kw: captured.update(settings=settings, sheets=sheets) or 0)
    monkeypatch.setattr(runner_module, "SheetsClient", lambda **kw: (_ for _ in ()).throw(AssertionError("試跑不應建立 Sheets 連線")))
    for k in ("SCRAPER_DRY_RUN", "SCRAPER_EXPERIMENTAL"):
        monkeypatch.delenv(k, raising=False)
    assert runner_module.main(["--dry-run", "--experimental"]) == 0
    assert captured["settings"].dry_run and captured["settings"].experimental and captured["sheets"] is None


def test_failure_messages_are_single_line_and_short(tmp_path, monkeypatch):
    import asyncio
    from core.browser import BrowserError
    from SeminarScraper.runner import scrape_all
    from tests.test_scraper_browser_fallback import FakeBrowser, spec

    noisy = "Page.goto: net::ERR_NAME_NOT_RESOLVED\nCall log:\n  - navigating to \"x\"\n" + "z" * 500
    (result,) = asyncio.run(scrape_all([spec()], Settings(request_delay=0.0, retry_backoff=0.0, max_retries=0),
                                       constant_transport(403, "no"), FakeBrowser(error=noisy), TODAY))
    assert result.status == "failed" and "\n" not in result.message and "Call log" in result.message
    assert all(len(part) < 400 for part in result.message.split("；"))

    summary = tmp_path / "s.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    runner_module._write_summary([result], 0)
    table_rows = [l for l in summary.read_text(encoding="utf-8").splitlines() if l.startswith("|")]
    assert len(table_rows) == 3                              # 表頭 + 分隔線 + 1 列：沒有被換行拆壞
