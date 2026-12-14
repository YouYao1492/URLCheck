"""URLChecker 設定：預設值 + 環境變數覆寫（空字串視為未設定）。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field

# 沿用舊版 index.js 寫死的主控試算表；可用環境變數 CONFIG_SPREADSHEET_ID 覆寫
DEFAULT_CONFIG_SPREADSHEET_ID = "1TDY7sx4qipdaMupf-MZgrgQRr2FKjZ4KuBXMHjMT9a8"


def _env(name: str) -> str | None:
    value = os.environ.get(name)
    return value.strip() if value and value.strip() else None


def _env_int(name: str, default: int) -> int:
    value = _env(name)
    return int(value) if value is not None else default


def _env_float(name: str, default: float) -> float:
    value = _env(name)
    return float(value) if value is not None else default


def _env_bool(name: str, default: bool) -> bool:
    value = _env(name)
    return default if value is None else value.lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Labels:
    """寫回試算表的狀態文字。"""
    ok: str = "成功"
    dead: str = "失效"
    uncertain: str = "待確認"   # 403/429/5xx/逾時/SSL 錯誤等：無法確定是否真的失效
    invalid: str = "格式錯誤"


@dataclass(frozen=True)
class Settings:
    config_spreadsheet_id: str = DEFAULT_CONFIG_SPREADSHEET_ID
    config_sheet_name: str = "配置"
    whitelist_sheet_name: str = "白名單"

    # 內容含任一關鍵字即判定失效（soft 404）。留空 = 停用。
    keywords: tuple[str, ...] = ()

    timeout: float = 10.0
    max_retries: int = 2
    retry_backoff: float = 1.0
    max_concurrency: int = 10
    per_host_concurrency: int = 2
    max_body_bytes: int = 256 * 1024
    verify_ssl: bool = True

    timezone: str = "Asia/Taipei"
    log_keep: int = 0            # 只保留最近 N 張日誌工作表；0 = 全部保留（不刪除）
    log_success: bool = True     # 日誌是否列出成功的網址
    write_delay: float = 1.0
    read_delay: float = 1.1       # Google 讀取配額為每分鐘 60 次，相隔 1.1 秒約 54 次

    labels: Labels = field(default_factory=Labels)

    @classmethod
    def from_env(cls) -> "Settings":
        raw_keywords = _env("URLCHECK_KEYWORDS") or ""
        keywords = tuple(k.strip() for k in raw_keywords.split("||") if k.strip())
        default_labels = Labels()
        return cls(
            config_spreadsheet_id=_env("CONFIG_SPREADSHEET_ID") or DEFAULT_CONFIG_SPREADSHEET_ID,
            keywords=keywords,
            timeout=_env_float("URLCHECK_TIMEOUT", 10.0),
            max_retries=_env_int("URLCHECK_MAX_RETRIES", 2),
            max_concurrency=_env_int("URLCHECK_CONCURRENCY", 10),
            per_host_concurrency=_env_int("URLCHECK_PER_HOST", 2),
            verify_ssl=_env_bool("URLCHECK_VERIFY_SSL", True),
            timezone=_env("URLCHECK_TZ") or "Asia/Taipei",
            log_keep=_env_int("URLCHECK_LOG_KEEP", 0),
            log_success=_env_bool("URLCHECK_LOG_SUCCESS", True),
            read_delay=_env_float("URLCHECK_READ_DELAY", 1.1),
            labels=Labels(
                ok=_env("URLCHECK_LABEL_OK") or default_labels.ok,
                dead=_env("URLCHECK_LABEL_DEAD") or default_labels.dead,
                uncertain=_env("URLCHECK_LABEL_UNCERTAIN") or default_labels.uncertain,
                invalid=_env("URLCHECK_LABEL_INVALID") or default_labels.invalid,
            ),
        )
