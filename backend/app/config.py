"""Runtime settings loaded from environment variables (.env supported)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

load_dotenv(PROJECT_DIR / ".env")


@dataclass(frozen=True)
class Settings:
    anthropic_api_key: str | None
    cache_dir: Path
    cache_ttl_seconds: int
    request_delay_seconds: float
    request_timeout_seconds: int
    max_retries: int


def get_settings() -> Settings:
    return Settings(
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        cache_dir=Path(os.getenv("NBA_CACHE_DIR", BACKEND_DIR / ".cache" / "nba_api")),
        cache_ttl_seconds=int(os.getenv("NBA_CACHE_TTL_SECONDS", "21600")),
        request_delay_seconds=float(os.getenv("NBA_REQUEST_DELAY_SECONDS", "0.6")),
        request_timeout_seconds=int(os.getenv("NBA_REQUEST_TIMEOUT_SECONDS", "30")),
        max_retries=int(os.getenv("NBA_MAX_RETRIES", "3")),
    )


def season_for(day: date) -> str:
    """NBA season string ("2026-27") that contains `day`. Seasons tip off in October."""
    start_year = day.year if day.month >= 10 else day.year - 1
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def previous_season(season: str) -> str:
    """"2026-27" -> "2025-26"."""
    start_year = int(season[:4]) - 1
    return f"{start_year}-{(start_year + 1) % 100:02d}"


def current_season() -> str:
    return season_for(date.today())
