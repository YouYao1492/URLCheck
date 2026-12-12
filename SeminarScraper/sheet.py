"""研討會資料表的讀寫：只動「表頭列」以下的範圍，表頭列上方（如第 1 列的統計）不會被修改。"""
from __future__ import annotations

import logging
from datetime import date

from core.sheets import column_to_letter, quote_sheet

from .config import Settings
from .models import Seminar
from .schema import BASE_COLUMNS, HEADERS, TOTAL_COLUMNS, from_row, to_row

log = logging.getLogger(__name__)


def read_previous(sheets, settings: Settings) -> list[Seminar]:
    """讀取目前試算表上的資料列（用來保留暫時抓不到的來源的舊資料）。"""
    q = quote_sheet(settings.sheet_name)
    first = settings.header_row + 1
    rows = sheets.get_values(
        settings.spreadsheet_id, f"{q}!A{first}:{column_to_letter(TOTAL_COLUMNS)}"
    )
    return [from_row(r) for r in rows if r and str(r[0]).strip()]


def write_table(
    sheets, settings: Settings, seminars: list[Seminar], today: date
) -> None:
    ncols = TOTAL_COLUMNS if settings.write_computed_columns else BASE_COLUMNS
    last = column_to_letter(ncols)
    q = quote_sheet(settings.sheet_name)
    h = settings.header_row

    values = [HEADERS[:ncols]] + [to_row(s, settings.keywords, today)[:ncols] for s in seminars]
    # 表頭與資料一次寫入；寫完才清除多餘的舊列，中途失敗不會讓表格變空
    sheets.update_values(settings.spreadsheet_id, f"{q}!A{h}:{last}{h + len(values) - 1}", values)
    try:
        sheets.clear_values(settings.spreadsheet_id, f"{q}!A{h + len(values)}:{last}")
    except Exception as exc:  # noqa: BLE001 - 範圍超出格線時會失敗，無害
        log.debug("清除多餘舊列時略過：%s", exc)
