"""端對端：記憶體版 Sheets + MockTransport，驗證合併、保留舊資料、寫入範圍與 exit code。"""
import importlib
from datetime import date

import httpx

from SeminarScraper.config import Settings
from SeminarScraper.models import Seminar
from SeminarScraper.runner import SiteSpec, run
from SeminarScraper.schema import HEADERS, to_row
from tests.fakes import FakeSheets

SID, SHEET = "S", "研討會"
TODAY = date(2026, 8, 1)
HTML = {"content-type": "text/html; charset=utf-8"}

TCHE_HTML = """<table><tr><th>活動日期</th><th>活動名稱</th><th>地點</th><th>詳細</th></tr>
<tr><td>2026/09/10</td><td>臨床試驗倫理研討會</td><td>台北</td><td><a href="/v/1">詳細</a></td></tr>
<tr><td>2026/08/20</td><td>Good Practice 講座</td><td>線上</td><td><a href="/v/2">詳細</a></td></tr></table>"""
TRPMA_HTML = """<table><tr><th>日期</th><th>名稱</th><th>主辦單位</th><th>地點</th></tr>
<tr><td>2026/10/15</td><td>新藥發展新聞稿</td><td>某某協會</td><td>南港</td></tr></table>"""
EMPTY_HTML = "<html><body><footer>地址 電話</footer></body></html>"

HOSTS = {"tche.test": TCHE_HTML, "trpma.test": TRPMA_HTML, "bmes.test": EMPTY_HTML}


def handler(req: httpx.Request) -> httpx.Response:
    if req.url.host in HOSTS:
        return httpx.Response(200, text=HOSTS[req.url.host], headers=HTML)
    return httpx.Response(500)          # dcb.test 等：伺服器錯誤


def spec(key, name, organizer, host):
    module = importlib.import_module(f"SeminarScraper.sites.{key}")
    return SiteSpec(key, name, organizer, f"https://{host}/list", module.scrape)


TCHE = spec("tche", "TCHE", "台灣臨床研究倫理學會", "tche.test")
TRPMA = spec("trpma", "TRPMA", "台灣研發型生技新藥發展協會", "trpma.test")
DCB = spec("dcb", "DCB", "財團法人生物技術開發中心", "dcb.test")        # 會 500
BMES = spec("bmes", "BMES", "台灣生物機電學會", "bmes.test")            # 頁面沒有活動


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


def test_happy_path_sorted_and_row1_untouched():
    fake = make_sheet([prev_row("舊活動", "TCHE", date(2026, 1, 1))])        # 舊資料會被新資料取代
    code = run(settings(), fake, sites=[TCHE, TRPMA], transport=httpx.MockTransport(handler), today=TODAY)
    assert code == 0

    grid = fake.grids[(SID, SHEET)]
    assert grid[0] == ["研討會", 0]                  # 第 1 列（使用者的統計）不動
    assert grid[1] == HEADERS
    rows = table(fake)
    assert [r[0] for r in rows] == ["Good Practice 講座", "臨床試驗倫理研討會", "新藥發展新聞稿"]   # 依日期排序
    first = rows[0]
    assert first[1] == "台灣臨床研究倫理學會"          # 沒有逐筆主辦單位時，用來源預設值
    assert first[2] == "2026-08-20" and first[8] == "TCHE"
    assert first[9:] == ["是", "講座", "否"]
    assert rows[2][1] == "某某協會"                   # TRPMA 每筆自帶主辦單位
    assert rows[2][9:] == ["否", "", "否"]


def test_failed_source_keeps_previous_upcoming_rows_only():
    fake = make_sheet([
        prev_row("DCB 即將舉行研討會", "DCB", date(2026, 9, 30)),
        prev_row("DCB 已結束研討會", "DCB", date(2026, 3, 1)),        # 已逾期 → 不保留
        prev_row("已停用來源的活動", "OLD", date(2026, 9, 1)),         # 來源已不在清單 → 不保留
    ])
    code = run(settings(), fake, sites=[TCHE, DCB], transport=httpx.MockTransport(handler), today=TODAY)
    titles = [r[0] for r in table(fake)]
    assert "DCB 即將舉行研討會" in titles
    assert "DCB 已結束研討會" not in titles and "已停用來源的活動" not in titles
    assert "臨床試驗倫理研討會" in titles
    assert code == 1                                   # 有來源失敗 → Actions 顯示失敗


def test_fail_on_source_error_can_be_disabled():
    fake = make_sheet([prev_row("DCB 活動", "DCB", date(2026, 9, 30))])
    code = run(settings(fail_on_source_error=False), fake, sites=[TCHE, DCB],
               transport=httpx.MockTransport(handler), today=TODAY)
    assert code == 0 and "DCB 活動" in [r[0] for r in table(fake)]


def test_zero_results_with_previous_rows_counts_as_failure():
    fake = make_sheet([prev_row("BMES 研討會", "BMES", date(2026, 9, 5))])
    code = run(settings(), fake, sites=[TCHE, BMES], transport=httpx.MockTransport(handler), today=TODAY)
    assert "BMES 研討會" in [r[0] for r in table(fake)]    # 沒有被清掉
    assert code == 1


def test_zero_results_without_previous_rows_is_fine():
    fake = make_sheet([])
    code = run(settings(), fake, sites=[TCHE, BMES], transport=httpx.MockTransport(handler), today=TODAY)
    assert code == 0


def test_all_sources_failed_does_not_touch_sheet():
    prev = [prev_row("DCB 活動", "DCB", date(2026, 9, 30))]
    fake = make_sheet(prev)
    before = [list(r) for r in fake.grids[(SID, SHEET)]]
    code = run(settings(), fake, sites=[DCB], transport=httpx.MockTransport(handler), today=TODAY)
    assert code == 1 and fake.grids[(SID, SHEET)] == before


def test_missing_worksheet_aborts_without_writing():
    fake = FakeSheets()
    fake.put(SID, "別的分頁", [["x"]])
    code = run(settings(), fake, sites=[TCHE], transport=httpx.MockTransport(handler), today=TODAY)
    assert code == 1 and (SID, SHEET) not in fake.grids


def test_stale_tail_rows_are_cleared():
    old = [prev_row(f"舊 {i}", "TCHE", date(2026, 9, 1)) for i in range(5)]
    fake = make_sheet(old)
    run(settings(), fake, sites=[TCHE], transport=httpx.MockTransport(handler), today=TODAY)
    assert [r[0] for r in table(fake)] == ["Good Practice 講座", "臨床試驗倫理研討會"]
    assert all(not any(r) for r in fake.grids[(SID, SHEET)][4:])     # 第 5 列以後全部清空


def test_computed_columns_can_be_left_to_sheet_formulas():
    fake = make_sheet([])
    grid = fake.grids[(SID, SHEET)]
    grid[1] = HEADERS[:]
    grid.append(["x"] * 9 + ["=公式J", "=公式K", "=公式L"])        # 使用者自己的公式（第 3 列）
    run(settings(write_computed_columns=False), fake, sites=[TCHE], transport=httpx.MockTransport(handler), today=TODAY)
    first = fake.grids[(SID, SHEET)][2]
    assert first[0] == "Good Practice 講座"
    assert first[9:] == ["=公式J", "=公式K", "=公式L"]               # J~L 沒被覆蓋
