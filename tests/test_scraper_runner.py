"""端對端：記憶體版 Sheets + 真實樣本頁，驗證合併、保留舊資料、寫入範圍與 exit code。"""
import importlib
from datetime import date

from SeminarScraper.config import Settings
from SeminarScraper.models import Seminar
from SeminarScraper.runner import SiteSpec, run
from SeminarScraper.schema import HEADERS, to_row
from tests.fakes import FakeSheets
from tests.helpers import constant_transport, fixture, routes_transport

SID, SHEET = "S", "研討會"
TODAY = date(2026, 11, 25)           # cutoff = 2026-10-26：TRPMA 只剩 12/04、11/30 兩場

EMPTY_BMES = "<html><body><div class='content1'><section><ul></ul></section></div></body></html>"
ROUTES = {
    "tche.test/list": fixture("tche", "list"),
    "D100011.aspx": fixture("tche", "detail"),
    "trpma.test/list": fixture("trpma", "list"),
    "event_454": fixture("trpma", "detail_454"),
    "bmes.test/list": EMPTY_BMES,
}
TRANSPORT = routes_transport(ROUTES, status_default=500)      # dcb.test 等沒有路由的網址 → 500


def spec(key, name, organizer, host):
    module = importlib.import_module(f"SeminarScraper.sites.{key}")
    return SiteSpec(key, name, organizer, f"https://{host}/list", module.scrape)


TCHE = spec("tche", "TCHE", "社團法人台灣醫務管理學會", "tche.test")
TRPMA = spec("trpma", "TRPMA", "台灣研發型生技新藥發展協會", "trpma.test")
DCB = spec("dcb", "DCB", "財團法人生物技術開發中心", "dcb.test")        # 會 500
BMES = spec("bmes", "BMES", "中華民國生物醫學工程學會", "bmes.test")     # 頁面正常但沒有活動


def settings(**kw):
    base = dict(spreadsheet_id=SID, sheet_name=SHEET, request_delay=0.0,
                retry_backoff=0.0, write_delay=0.0, max_retries=1, browser_enabled=False)
    base.update(kw)
    return Settings(**base)


def prev_row(title, source, start, **kw):
    s = Seminar(title=title, source=source, organizer="舊主辦", start=start, link="https://old.test", **kw)
    return to_row(s, Settings().keywords, TODAY)


def make_sheet(prev_rows):
    fake = FakeSheets()
    fake.put(SID, SHEET, [["研討會", 0], HEADERS, *prev_rows])
    return fake


def table(fake, ncols=12):
    return [r + [""] * (ncols - len(r)) for r in fake.grids[(SID, SHEET)][2:] if r and r[0]]


def do_run(fake, sites, **kw):
    return run(settings(**kw), fake, sites=sites, transport=TRANSPORT, today=TODAY)


def test_happy_path_sorted_and_row1_untouched():
    fake = make_sheet([prev_row("舊活動", "TCHE", date(2026, 12, 1))])        # 舊資料會被新資料取代
    assert do_run(fake, [TCHE, TRPMA]) == 0

    grid = fake.grids[(SID, SHEET)]
    assert grid[0] == ["研討會", 0]                   # 第 1 列（使用者的統計）不動
    assert grid[1] == HEADERS
    rows = table(fake)
    assert [r[2] for r in rows] == ["2026-11-30", "2026-12-04", "2026-12-23"]      # 依活動日期排序
    assert all(r[8] in ("TRPMA", "TCHE") for r in rows)

    tche_row = rows[2]
    assert tche_row[0] == "醫療品質改善實務分享研討會"
    assert tche_row[1].startswith("社團法人台灣醫務管理學會")       # 逐筆主辦單位優先於來源預設值
    assert "阮綜合醫院" in tche_row[3] and tche_row[5] == "2026-12-16" and tche_row[8] == "TCHE"
    assert tche_row[9:] == ["是", "研討會、課程", "否"]
    assert "D100011.aspx?actid=" in tche_row[7]


def test_failed_source_keeps_previous_upcoming_rows_only():
    fake = make_sheet([
        prev_row("DCB 即將舉行研討會", "DCB", date(2026, 12, 30)),
        prev_row("DCB 已結束研討會", "DCB", date(2026, 3, 1)),        # 已逾期 → 不保留
        prev_row("已停用來源的活動", "OLD", date(2026, 12, 1)),        # 來源已不在清單 → 不保留
    ])
    code = do_run(fake, [TCHE, DCB])
    titles = [r[0] for r in table(fake)]
    assert "DCB 即將舉行研討會" in titles and "醫療品質改善實務分享研討會" in titles
    assert "DCB 已結束研討會" not in titles and "已停用來源的活動" not in titles
    assert code == 1                                   # 有來源失敗 → Actions 顯示失敗


def test_fail_on_source_error_can_be_disabled():
    fake = make_sheet([prev_row("DCB 活動", "DCB", date(2026, 12, 30))])
    code = do_run(fake, [TCHE, DCB], fail_on_source_error=False)
    assert code == 0 and "DCB 活動" in [r[0] for r in table(fake)]


def test_zero_results_with_previous_rows_counts_as_failure():
    fake = make_sheet([prev_row("BMES 研討會", "BMES", date(2026, 12, 5))])
    code = do_run(fake, [TCHE, BMES])
    assert "BMES 研討會" in [r[0] for r in table(fake)]    # 沒有被清掉
    assert code == 1


def test_zero_results_without_previous_rows_is_fine():
    assert do_run(make_sheet([]), [TCHE, BMES]) == 0


def test_all_sources_failed_does_not_touch_sheet():
    fake = make_sheet([prev_row("DCB 活動", "DCB", date(2026, 12, 30))])
    before = [list(r) for r in fake.grids[(SID, SHEET)]]
    assert do_run(fake, [DCB]) == 1 and fake.grids[(SID, SHEET)] == before


def test_missing_worksheet_aborts_without_writing():
    fake = FakeSheets()
    fake.put(SID, "別的分頁", [["x"]])
    assert do_run(fake, [TCHE]) == 1 and (SID, SHEET) not in fake.grids


def test_stale_tail_rows_are_cleared():
    fake = make_sheet([prev_row(f"舊 {i}", "TCHE", date(2026, 12, 1)) for i in range(5)])
    do_run(fake, [TCHE])
    assert [r[0] for r in table(fake)] == ["醫療品質改善實務分享研討會"]
    assert all(not any(r) for r in fake.grids[(SID, SHEET)][3:])     # 第 4 列以後全部清空


def test_events_past_the_keep_window_are_not_written():
    fake = make_sheet([])
    run(settings(keep_past_days=0), fake, sites=[TRPMA], transport=TRANSPORT, today=date(2026, 12, 5))
    assert [r[2] for r in table(fake)] == []             # 12/04、11/30 都早於今天 → 全部略過（0 筆也不會寫入）


def test_organizer_placeholder_is_replaced():
    from SeminarScraper.runner import SourceResult, assemble
    site = SiteSpec("x", "X", "社團法人某學會", "https://x", None)
    seminar = Seminar(title="t", organizer="本會、某醫院", start=date(2026, 12, 1))
    (out,) = assemble([SourceResult(site, "ok", [seminar])], [], TODAY)
    assert out.organizer == "社團法人某學會、某醫院"


def test_computed_columns_can_be_left_to_sheet_formulas():
    fake = make_sheet([])
    grid = fake.grids[(SID, SHEET)]
    grid.append(["x"] * 9 + ["=公式J", "=公式K", "=公式L"])        # 使用者自己的公式（第 3 列）
    do_run(fake, [TCHE], write_computed_columns=False)
    first = fake.grids[(SID, SHEET)][2]
    assert first[0] == "醫療品質改善實務分享研討會"
    assert first[9:] == ["=公式J", "=公式K", "=公式L"]               # J~L 沒被覆蓋
