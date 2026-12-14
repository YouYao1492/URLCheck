"""執行結果的檔案輸出：seminars.csv（可用 Excel 開啟）與 sources.json（各來源的狀態）。"""
from __future__ import annotations

import csv
import json
import logging
from datetime import date
from pathlib import Path

from .models import Seminar
from .schema import HEADERS, to_row

log = logging.getLogger(__name__)


def write_outputs(output_dir: str, seminars: list[Seminar], results, keywords: tuple[str, ...], today: date) -> None:
    if not output_dir:
        return
    try:
        root = Path(output_dir)
        root.mkdir(parents=True, exist_ok=True)
        with (root / "seminars.csv").open("w", encoding="utf-8-sig", newline="") as fh:     # BOM：Excel 直接開不會亂碼
            writer = csv.writer(fh)
            writer.writerow(HEADERS)
            writer.writerows(to_row(s, keywords, today) for s in seminars)
        (root / "sources.json").write_text(
            json.dumps([
                {"source": r.site.name, "status": r.status, "mode": r.mode,
                 "count": len(r.seminars), "retained": r.retained, "message": r.message}
                for r in results
            ], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        log.warning("無法輸出結果檔案：%s", exc)
