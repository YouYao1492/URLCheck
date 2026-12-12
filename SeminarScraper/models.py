from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class Seminar:
    """一筆活動。日期以 date 表示，輸出到試算表時才轉成文字。"""
    title: str
    link: str = ""
    start: date | None = None          # 實際活動開始日
    end: date | None = None            # 實際活動結束日（單日活動為 None）
    location: str = ""
    organizer: str = ""                # 空白時由主流程補上該來源的預設主辦單位
    reg_start: date | None = None
    reg_end: date | None = None
    description: str = ""
    source: str = ""                   # 由主流程填入（config.SITES 的 name）
