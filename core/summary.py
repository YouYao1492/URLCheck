"""GitHub Actions 執行摘要（非 Actions 環境不做事）。"""
from __future__ import annotations

import logging
import os

log = logging.getLogger(__name__)


def append_step_summary(lines: list[str]) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError:
        log.warning("無法寫入 GITHUB_STEP_SUMMARY")
