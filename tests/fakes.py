"""測試用：記憶體版 Google Sheets。"""
import re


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

    def _get(self, sid, range_):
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

    def _update(self, sid, range_, values):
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

    def _clear(self, sid, range_):
        sheet, c1, r1, c2, r2 = self._parse(range_)
        grid = self.grids[(sid, sheet)]
        for r in range(r1 - 1, r2 or len(grid)):
            for c in range(c1 - 1, c2):
                if r < len(grid) and c < len(grid[r]):
                    grid[r][c] = ""

    # --- 公開介面：同時記錄 API 呼叫次數（一個批次 = 一次呼叫），測試用來驗證配額用量 ---
    reads = writes = batch_calls = 0

    def get_values(self, sid, range_):
        self.reads += 1
        return self._get(sid, range_)

    def batch_get_values(self, sid, ranges):
        self.reads += 1
        return [self._get(sid, r) for r in ranges]

    def update_values(self, sid, range_, values):
        self.writes += 1
        self._update(sid, range_, values)

    def clear_values(self, sid, range_):
        self.writes += 1
        self._clear(sid, range_)

    def batch_update_values(self, sid, data):
        self.writes += 1
        self.batch_calls += 1
        for range_, values in data:
            self._update(sid, range_, values)

    def batch_clear_values(self, sid, ranges):
        self.writes += 1
        for range_ in ranges:
            self._clear(sid, range_)

    def list_sheets(self, sid):
        return [{"title": t, "sheetId": i} for t, i in self.meta[sid].items()]

    def add_sheet(self, sid, title, **kw):
        self.put(sid, title, [])
        return self.meta[sid][title]

    def delete_sheet(self, sid, sheet_id):
        title = next(t for t, i in self.meta[sid].items() if i == sheet_id)
        del self.meta[sid][title]
        del self.grids[(sid, title)]
