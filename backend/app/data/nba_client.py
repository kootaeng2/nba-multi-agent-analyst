"""Thin wrapper around nba_api with disk caching, retries and failure logging.

Every request goes through `NBAClient.fetch`, which:
  1. returns a fresh cached response if one exists (TTL from settings),
  2. otherwise calls stats.nba.com with exponential-backoff retries,
  3. on final failure falls back to a *stale* cache entry (logged as a warning),
  4. and if there is nothing cached, raises `DataUnavailableError` naming the endpoint.

The fetched-at timestamp is kept with every result so the UI can show data freshness.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

import pandas as pd
import requests
from nba_api.stats.endpoints import (
    commonteamroster,
    leaguedashplayerstats,
    leaguedashteamstats,
    scheduleleaguev2,
)

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)


class DataUnavailableError(RuntimeError):
    """Raised when an endpoint could not be fetched and no cached copy exists."""


@dataclass
class FetchResult:
    frames: list[pd.DataFrame]
    fetched_at: datetime
    from_cache: bool
    stale: bool = False


class NBAClient:
    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.settings.cache_dir.mkdir(parents=True, exist_ok=True)
        self._last_request_at = 0.0
        # Human-readable record of every endpoint that failed or served stale data this run.
        self.failures: list[str] = []

    # ---- generic fetch -------------------------------------------------

    def fetch(self, endpoint_cls: Callable[..., Any], max_age_seconds: float | None = None,
              **params: Any) -> FetchResult:
        """max_age_seconds overrides the cache TTL (e.g. when looking for fresh final scores)."""
        ttl = self.settings.cache_ttl_seconds if max_age_seconds is None else max_age_seconds
        name = getattr(endpoint_cls, "__name__", str(endpoint_cls))
        path = self.settings.cache_dir / f"{name}_{_cache_key(params)}.json"

        cached = _read_cache(path)
        if cached and _age_seconds(cached.fetched_at) < ttl:
            return cached

        last_error: Exception | None = None
        for attempt in range(1, self.settings.max_retries + 1):
            self._throttle()
            try:
                endpoint = endpoint_cls(timeout=self.settings.request_timeout_seconds, **params)
                frames = endpoint.get_data_frames()
                result = FetchResult(frames=frames, fetched_at=datetime.now(timezone.utc), from_cache=False)
                _write_cache(path, result)
                return result
            except Exception as exc:  # nba_api surfaces requests/JSON errors untyped
                last_error = exc
                wait = 2 ** attempt
                logger.warning("%s %s failed (attempt %d/%d): %s", name, params, attempt,
                               self.settings.max_retries, exc)
                if attempt < self.settings.max_retries:
                    time.sleep(wait)

        if cached:
            msg = f"{name} {params}: live fetch failed, using stale cache from {cached.fetched_at.isoformat()}"
            logger.warning(msg)
            self.failures.append(msg)
            cached.stale = True
            return cached

        msg = f"{name} {params}: unavailable ({last_error})"
        logger.error(msg)
        self.failures.append(msg)
        raise DataUnavailableError(msg) from last_error

    def fetch_url(self, url: str, ttl_seconds: float | None = None) -> bytes | None:
        """GET a non-stats URL (e.g. injury report) with retries and a disk cache.

        Returns None on 403/404 (the file doesn't exist yet), raises DataUnavailableError if the
        server can't be reached and nothing is cached. ttl_seconds=None caches forever.
        """
        path = self.settings.cache_dir / f"url_{_cache_key({'url': url})}.bin"
        if path.exists() and (ttl_seconds is None or time.time() - path.stat().st_mtime < ttl_seconds):
            return path.read_bytes()

        last_error: Exception | None = None
        for attempt in range(1, self.settings.max_retries + 1):
            self._throttle()
            try:
                resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0"},
                                    timeout=self.settings.request_timeout_seconds)
                if resp.status_code in (403, 404):
                    return None
                resp.raise_for_status()
                path.write_bytes(resp.content)
                return resp.content
            except requests.RequestException as exc:
                last_error = exc
                logger.warning("GET %s failed (attempt %d/%d): %s", url, attempt, self.settings.max_retries, exc)
                if attempt < self.settings.max_retries:
                    time.sleep(2 ** attempt)

        if path.exists():
            msg = f"GET {url}: live fetch failed, using stale cache"
            logger.warning(msg)
            self.failures.append(msg)
            return path.read_bytes()
        msg = f"GET {url}: unavailable ({last_error})"
        logger.error(msg)
        self.failures.append(msg)
        raise DataUnavailableError(msg) from last_error

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_at
        if elapsed < self.settings.request_delay_seconds:
            time.sleep(self.settings.request_delay_seconds - elapsed)
        self._last_request_at = time.monotonic()

    # ---- typed helpers -------------------------------------------------

    def team_roster(self, team_id: int, season: str) -> FetchResult:
        return self.fetch(commonteamroster.CommonTeamRoster, team_id=team_id, season=season)

    def player_stats(self, team_id: int, season: str, measure: str = "Base",
                     starter_bench: str = "") -> FetchResult:
        """Season totals for every player who has appeared for `team_id`.

        measure: "Base" (MIN, PTS, ...) or "Advanced" (PIE, NET_RATING, ...).
        starter_bench: "" for all games, "Starters" to count only games started.
        """
        return self.fetch(
            leaguedashplayerstats.LeagueDashPlayerStats,
            season=season,
            team_id_nullable=team_id,
            measure_type_detailed_defense=measure,
            per_mode_detailed="Totals",
            starter_bench_nullable=starter_bench,
        )

    def league_player_stats(self, season: str, measure: str = "Base") -> FetchResult:
        """Season totals for every player in the league (one row per player, across teams)."""
        return self.fetch(
            leaguedashplayerstats.LeagueDashPlayerStats,
            season=season,
            measure_type_detailed_defense=measure,
            per_mode_detailed="Totals",
        )

    def team_stats(self, season: str, measure: str = "Advanced", starter_bench: str = "",
                   last_n_games: int = 0) -> FetchResult:
        """League-wide team stats. starter_bench="Bench" gives bench-unit ratings."""
        return self.fetch(
            leaguedashteamstats.LeagueDashTeamStats,
            season=season,
            measure_type_detailed_defense=measure,
            starter_bench_nullable=starter_bench,
            last_n_games=last_n_games,
        )

    def schedule(self, season: str, max_age_seconds: float | None = None) -> FetchResult:
        """Full league schedule (played and upcoming games) for a season."""
        return self.fetch(scheduleleaguev2.ScheduleLeagueV2, max_age_seconds=max_age_seconds, season=season)


# ---- cache helpers -----------------------------------------------------

def _cache_key(params: dict[str, Any]) -> str:
    raw = json.dumps(params, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _age_seconds(ts: datetime) -> float:
    return (datetime.now(timezone.utc) - ts).total_seconds()


def _write_cache(path, result: FetchResult) -> None:
    payload = {
        "fetched_at": result.fetched_at.isoformat(),
        "frames": [json.loads(df.to_json(orient="split", index=False)) for df in result.frames],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _read_cache(path) -> FetchResult | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        frames = [pd.DataFrame(f["data"], columns=f["columns"]) for f in payload["frames"]]
        return FetchResult(frames=frames, fetched_at=datetime.fromisoformat(payload["fetched_at"]),
                           from_cache=True)
    except (OSError, ValueError, KeyError) as exc:
        logger.warning("Ignoring unreadable cache file %s: %s", path, exc)
        return None
