"""端對端：用記憶體版 Sheets + MockTransport 跑完整流程。"""
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from tests.fakes import FakeSheets
from URLChecker.config import Settings
from URLChecker.runner import run

CONFIG_ID = "CONFIG"
TARGET_ID = "TARGET"


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/gone":
        return httpx.Response(404)
    if request.url.path == "/blocked":
        return httpx.Response(403)
    return httpx.Response(200)


def test_end_to_end():
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [
        ["名稱", "試算表ID", "工作表", "網址欄", "結果欄"],
        ["範例", TARGET_ID, "Data Sheet", 2, 3],
        ["壞掉", "", "", "", ""],
    ])
    fake.put(CONFIG_ID, "白名單", [["白名單"], ["https://white.test"]])
    fake.put(TARGET_ID, "Data Sheet", [
        ["標題", "網址", "狀態"],
        ["a", "https://a.test/ok", "舊狀態"],
        ["b", "https://a.test/gone"],
        ["c", "https://white.test/anything"],
        ["d", "hello world"],
        ["e", ""],
        ["f", "b.test/blocked"],
        ["g", "https://a.test/ok"],
    ])
    # 上次比較長：第 9、10 列是殘留的舊狀態
    fake.grids[(TARGET_ID, "Data Sheet")] += [["", "", "殘留1"], ["", "", "殘留2"]]

    now = datetime(2026, 12, 12, 8, 30, tzinfo=ZoneInfo("Asia/Taipei"))
    code = run(Settings(config_spreadsheet_id=CONFIG_ID, retry_backoff=0.0, write_delay=0.0),
               fake, transport=httpx.MockTransport(handler), now=now)
    assert code == 0

    status = [r[2] if len(r) > 2 else "" for r in fake.grids[(TARGET_ID, "Data Sheet")]]
    assert status[0] == "狀態"                       # 表頭不動
    assert status[1:8] == ["成功", "失效", "成功", "格式錯誤", "", "待確認", "成功"]
    assert status[8:] == ["", ""]                    # 殘留的舊狀態已清除

    log_rows = fake.grids[(CONFIG_ID, "2026-12-12-08:30")]
    flat = {r[0]: r[1] for r in log_rows if len(r) > 1 and r[0]}
    assert flat["檢查日期"] == "2026-12-12"
    assert flat["失效數量"] == 1 and flat["待確認數量"] == 1 and flat["網址格式錯誤"] == 1
    assert flat["白名單略過"] == 1 and flat["成功數量（含白名單）"] == 3
    assert any("https://a.test/gone" in r for r in log_rows)


def test_missing_target_sheet_sets_exit_code_1():
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [["名稱", "id", "s", "c", "o"], ["x", "NOPE", "Missing", 1, 2]])
    fake.put(CONFIG_ID, "白名單", [["白名單"]])
    code = run(Settings(config_spreadsheet_id=CONFIG_ID, write_delay=0.0), fake,
               transport=httpx.MockTransport(handler),
               now=datetime(2026, 12, 12, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")))
    assert code == 1
    rows = fake.grids[(CONFIG_ID, "2026-12-12-09:00")]
    assert any("讀取失敗" in str(cell) for r in rows for cell in r)


def test_log_pruning():
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [["h"]])
    fake.put(CONFIG_ID, "白名單", [["h"]])
    for d in ("2026-01-01-00:00", "2026-02-01-00:00", "2026-03-01-00:00"):
        fake.put(CONFIG_ID, d, [])
    run(Settings(config_spreadsheet_id=CONFIG_ID, write_delay=0.0, log_keep=2), fake,
        now=datetime(2026, 12, 12, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")))
    titles = set(fake.meta[CONFIG_ID])
    assert titles == {"配置", "白名單", "2026-12-12-09:00", "2026-03-01-00:00"}


# ---- 批次寫入 / 失敗隔離 ----
def _two_sheet_setup():
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [
        ["名稱", "id", "s", "c", "o"],
        ["a", TARGET_ID, "Sheet A", 1, 2],
        ["b", TARGET_ID, "Sheet B", 1, 2],
    ])
    fake.put(CONFIG_ID, "白名單", [["白名單"]])
    fake.put(TARGET_ID, "Sheet A", [["h", "h"], ["https://a.test/ok"], ["https://a.test/gone"]])
    fake.put(TARGET_ID, "Sheet B", [["h", "h"], ["https://a.test/ok"], ["N/A"], ["a b c"]])
    return fake


NOW = datetime(2026, 12, 12, 9, 0, tzinfo=ZoneInfo("Asia/Taipei"))


def test_writes_are_batched_per_spreadsheet():
    fake = _two_sheet_setup()
    code = run(Settings(config_spreadsheet_id=CONFIG_ID, retry_backoff=0.0, write_delay=0.0), fake,
               transport=httpx.MockTransport(handler), now=NOW)
    assert code == 0
    assert fake.batch_calls == 1                      # 兩個工作表、同一個試算表 → 只打一次批次寫入
    assert [r[1] for r in fake.grids[(TARGET_ID, "Sheet A")][1:]] == ["成功", "失效"]
    assert [r[1] for r in fake.grids[(TARGET_ID, "Sheet B")][1:]] == ["成功", "格式錯誤", "格式錯誤"]


def test_batch_failure_falls_back_and_isolates_bad_sheet():
    fake = _two_sheet_setup()

    def batch_boom(sid, data):
        raise RuntimeError("batch rejected")
    fake.batch_update_values = batch_boom

    original_update = fake.update_values

    def update(sid, range_, values):
        if "Sheet B" in range_:
            raise PermissionError("The caller does not have permission")
        return original_update(sid, range_, values)
    fake.update_values = update

    code = run(Settings(config_spreadsheet_id=CONFIG_ID, retry_backoff=0.0, write_delay=0.0), fake,
               transport=httpx.MockTransport(handler), now=NOW)
    assert code == 1
    assert [r[1] for r in fake.grids[(TARGET_ID, "Sheet A")][1:]] == ["成功", "失效"]   # 好的工作表照常寫入
    log_rows = fake.grids[(CONFIG_ID, "2026-12-12-09:00")]
    errors = [r for r in log_rows if "寫回失敗" in " ".join(map(str, r))]
    assert len(errors) == 1 and "Sheet B" in errors[0] and "permission" in " ".join(map(str, errors[0]))


def test_invalid_rows_in_log_carry_reasons():
    fake = _two_sheet_setup()
    run(Settings(config_spreadsheet_id=CONFIG_ID, retry_backoff=0.0, write_delay=0.0), fake,
        transport=httpx.MockTransport(handler), now=NOW)
    log_rows = fake.grids[(CONFIG_ID, "2026-12-12-09:00")]
    details = {r[4]: r[5] for r in log_rows if len(r) > 5 and r[4] in ("N/A", "a b c")}
    assert "不像網址" in details["N/A"] and "含空白" in details["a b c"]


# ---------------- 配額用量：批次讀取、沒變動不寫入 ----------------
def _many_sheets_fixture(n_per_sheet=3):
    """2 份試算表、共 6 個目標工作表。"""
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [["名稱", "id", "s", "c", "o"]] + [
        [f"x{i}", sid, f"S{j}", 2, 3] for i, (sid, j) in enumerate(
            (sid, j) for sid in ("T1", "T2") for j in range(n_per_sheet))])
    fake.put(CONFIG_ID, "白名單", [["白名單"]])
    for sid in ("T1", "T2"):
        for j in range(n_per_sheet):
            fake.put(sid, f"S{j}", [["標題", "網址", "狀態"], ["a", "https://a.test/ok"], ["b", "https://a.test/gone"]])
    return fake


def _run_many(fake):
    return run(Settings(config_spreadsheet_id=CONFIG_ID, retry_backoff=0.0, write_delay=0.0), fake,
               transport=httpx.MockTransport(handler), now=datetime(2026, 12, 12, 8, 0, tzinfo=ZoneInfo("Asia/Taipei")))


def test_reads_scale_with_spreadsheets_not_sheets():
    fake = _many_sheets_fixture()
    assert _run_many(fake) == 0
    # 白名單 1 + 配置 1 + 每份試算表 1 次批次讀取（各含 3 個工作表）= 4；舊版逐一讀取會是 8
    assert fake.reads == 4


def test_second_run_writes_nothing_when_statuses_are_unchanged():
    fake = _many_sheets_fixture()
    _run_many(fake)
    assert fake.batch_calls == 2                            # 第一次：每份試算表各 1 次批次寫入
    fake.batch_calls = 0
    fake.writes = 0
    fake.meta[CONFIG_ID].pop("2026-12-12-08:00")            # 同一分鐘重跑會覆蓋日誌，這裡避免干擾
    del fake.grids[(CONFIG_ID, "2026-12-12-08:00")]
    assert _run_many(fake) == 0
    assert fake.batch_calls == 0                            # 狀態都沒變 → 完全不寫資料工作表
    log = fake.grids[(CONFIG_ID, "2026-12-12-08:00")]
    stats = {r[0]: r[1] for r in log if len(r) > 1 and r[0]}
    assert stats["更新的工作表"] == 0 and stats["無變動略過"] == 6


def test_only_changed_sheets_are_rewritten():
    fake = _many_sheets_fixture()
    _run_many(fake)
    fake.grids[("T1", "S1")][1][2] = "失效"                  # 有人手動改了一格
    fake.batch_calls = 0
    fake.meta[CONFIG_ID].pop("2026-12-12-08:00")
    del fake.grids[(CONFIG_ID, "2026-12-12-08:00")]
    _run_many(fake)
    assert fake.batch_calls == 1                            # 只有 T1 需要寫
    assert fake.grids[("T1", "S1")][1][2] == "成功"


def test_untouched_status_column_when_no_urls_are_read():
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [["h"], ["x", TARGET_ID, "Data", 5, 3]])     # 網址欄設成空的第 5 欄
    fake.put(CONFIG_ID, "白名單", [["白名單"]])
    fake.put(TARGET_ID, "Data", [["標題", "網址", "狀態"], ["a", "https://a.test/ok", "成功"], ["b", "https://a.test/gone", "失效"]])
    _run_many_target = run(Settings(config_spreadsheet_id=CONFIG_ID, write_delay=0.0), fake,
                           transport=httpx.MockTransport(handler),
                           now=datetime(2026, 12, 12, 9, 0, tzinfo=ZoneInfo("Asia/Taipei")))
    assert [r[2] for r in fake.grids[(TARGET_ID, "Data")][1:]] == ["成功", "失效"]       # 狀態欄沒被清空


def test_batch_read_failure_is_isolated_to_the_bad_sheet():
    fake = FakeSheets()
    fake.put(CONFIG_ID, "配置", [["h"], ["x", TARGET_ID, "Good", 2, 3], ["y", TARGET_ID, "Missing", 2, 3]])
    fake.put(CONFIG_ID, "白名單", [["白名單"]])
    fake.put(TARGET_ID, "Good", [["標題", "網址", "狀態"], ["a", "https://a.test/ok"]])
    code = run(Settings(config_spreadsheet_id=CONFIG_ID, write_delay=0.0), fake,
               transport=httpx.MockTransport(handler),
               now=datetime(2026, 12, 12, 9, 30, tzinfo=ZoneInfo("Asia/Taipei")))
    assert code == 1
    assert fake.grids[(TARGET_ID, "Good")][1][2] == "成功"          # 好的工作表不受影響
    log = fake.grids[(CONFIG_ID, "2026-12-12-09:30")]
    assert any("Missing" in str(c) and "讀取失敗" in str(r) for r in log for c in r[:3])
