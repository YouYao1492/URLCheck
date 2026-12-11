"""端對端：用記憶體版 Sheets + MockTransport 跑完整流程。"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from URLChecker.config import Settings
from URLChecker.runner import run

CONFIG_ID = "CONFIG"
TARGET_ID = "TARGET"


def col_idx(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


class FakeSheets:
    def __init__(self):
        self.grids = {}          # (spreadsheet, sheet) -> list[list]
        self.meta = {}           # spreadsheet -> {title: id}
        self.next_id = 100

    def put(self, sid, sheet, rows):
        self.grids[(sid, sheet)] = [list(r) for r in rows]
        self.meta.setdefault(sid, {})[sheet] = self.next_id
        self.next_id += 1

    @staticmethod
    def _parse(range_):
        m = re.match(r"^'(.+)'!([A-Z]+)(\d*)(?::([A-Z]+)(\d*))?$", range_.replace("''", "'"))
        sheet, c1, r1, c2, r2 = m.groups()
        c2 = c2 or c1
        return sheet, col_idx(c1), int(r1 or 1), col_idx(c2), int(r2) if r2 else None

    def get_values(self, sid, range_):
        sheet, c1, r1, c2, r2 = self._parse(range_)
        grid = self.grids[(sid, sheet)]
        rows = []
        for r in grid[r1 - 1:(r2 or len(grid))]:
            cells = [(r[c - 1] if c - 1 < len(r) else "") for c in range(c1, c2 + 1)]
            while cells and cells[-1] in ("", None):
                cells.pop()
            rows.append(cells)
        while rows and not rows[-1]:
            rows.pop()
        return rows

    def update_values(self, sid, range_, values):
        sheet, c1, r1, _, _ = self._parse(range_)
        grid = self.grids[(sid, sheet)]
        for i, row in enumerate(values):
            while len(grid) < r1 - 1 + i + 1:
                grid.append([])
            for j, v in enumerate(row):
                line = grid[r1 - 1 + i]
                while len(line) < c1 + j:
                    line.append("")
                line[c1 - 1 + j] = v

    def clear_values(self, sid, range_):
        sheet, c1, r1, _, r2 = self._parse(range_)
        grid = self.grids[(sid, sheet)]
        for r in range(r1 - 1, r2 or len(grid)):
            if r < len(grid) and c1 - 1 < len(grid[r]):
                grid[r][c1 - 1] = ""

    def list_sheets(self, sid):
        return [{"title": t, "sheetId": i} for t, i in self.meta[sid].items()]

    def add_sheet(self, sid, title, **kw):
        self.put(sid, title, [])
        return self.meta[sid][title]

    def delete_sheet(self, sid, sheet_id):
        title = next(t for t, i in self.meta[sid].items() if i == sheet_id)
        del self.meta[sid][title]
        del self.grids[(sid, title)]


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
