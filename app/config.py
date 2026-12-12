"""Zentrale Konfiguration: Umgebungsvariablen, .env und config.json."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.getenv("GEWINNSPIEL_CONFIG", str(BASE_DIR / "config.json")))

load_dotenv(BASE_DIR / ".env")

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 GewinnspielRadar/1.0"
)


@dataclass
class Settings:
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o-mini"
    database_url: str = "sqlite:///./gewinnspiel_radar.db"
    request_timeout: float = 20.0
    max_items_per_source: int = 20
    max_llm_items_per_scan: int = 25
    scheduler_enabled: bool = False
    scheduler_interval_minutes: int = 60
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    telegram_min_score: int = 70
    config_path: Path = field(default=CONFIG_PATH)

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key.strip())

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token.strip() and self.telegram_chat_id.strip())

    def file_config(self) -> dict[str, Any]:
        try:
            with open(self.config_path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            return data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def initial_sources(self) -> list[dict[str, Any]]:
        raw = self.file_config().get("sources", [])
        return [item for item in raw if isinstance(item, dict) and item.get("url")]

    def scheduler_config(self) -> tuple[bool, int]:
        data = self.file_config().get("scheduler", {}) or {}
        enabled = self.scheduler_enabled or bool(data.get("enabled", False))
        # Priorität: Umgebungsvariable > config.json > Standardwert.
        try:
            if os.getenv("SCHEDULER_INTERVAL_MINUTES"):
                interval = int(os.environ["SCHEDULER_INTERVAL_MINUTES"])
            else:
                interval = int(data.get("interval_minutes", self.scheduler_interval_minutes))
        except (TypeError, ValueError):
            interval = self.scheduler_interval_minutes
        return enabled, max(5, interval)


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return max(minimum, min(maximum, int(os.getenv(name, str(default)))))
    except (TypeError, ValueError):
        return default


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings(
        llm_api_key=os.getenv("LLM_API_KEY", "").strip(),
        llm_base_url=os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/"),
        llm_model=os.getenv("LLM_MODEL", "gpt-4o-mini").strip(),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./gewinnspiel_radar.db"),
        request_timeout=float(os.getenv("REQUEST_TIMEOUT", "20")),
        max_items_per_source=int(os.getenv("MAX_ITEMS_PER_SOURCE", "20")),
        max_llm_items_per_scan=int(os.getenv("MAX_LLM_ITEMS_PER_SCAN", "25")),
        scheduler_enabled=_env_bool("SCHEDULER_ENABLED", False),
        scheduler_interval_minutes=int(os.getenv("SCHEDULER_INTERVAL_MINUTES", "60")),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        telegram_min_score=_env_int("TELEGRAM_MIN_SCORE", 70, 0, 100),
    )
