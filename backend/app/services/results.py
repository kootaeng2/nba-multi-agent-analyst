"""Fetch final scores for predicted games."""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date

from app.clock import today_et
from app.config import season_for
from app.data.game_data import parse_schedule
from app.data.nba_client import DataUnavailableError, NBAClient
from app.db.store import Store

logger = logging.getLogger(__name__)

RESULTS_MAX_AGE_SECONDS = 600


def update_results(store: Store, client: NBAClient, today: date | None = None) -> dict:
    """Record scores for predicted games that have finished.

    Scores come only from a schedule fetched now: a stale copy is reported, never graded from
    silently. Returns what happened so the caller can show it.
    """
    today = today or today_et()
    known = store.results()
    pending = defaultdict(dict)
    for p in store.predictions():
        if p.game_id not in known and date.fromisoformat(p.date_et) <= today:
            pending[season_for(date.fromisoformat(p.date_et))][p.game_id] = p

    out: dict = {"updated": [], "not_final": [], "errors": [], "data_as_of_utc": None}
    for season, games in pending.items():
        try:
            res = client.schedule(season, max_age_seconds=RESULTS_MAX_AGE_SECONDS)
        except DataUnavailableError as exc:
            out["errors"].append(str(exc))
            continue
        if res.stale:
            out["errors"].append(f"{season} schedule is stale ({res.fetched_at.isoformat(timespec='minutes')}); "
                                 "results not updated")
            continue
        out["data_as_of_utc"] = res.fetched_at.isoformat(timespec="seconds")
        schedule = {g.game_id: g for g in parse_schedule(res.frames[0])}
        for game_id, p in games.items():
            label = f"{p.date_et} {p.away}@{p.home}"
            g = schedule.get(game_id)
            if g is None:
                out["errors"].append(f"{label}: game {game_id} not in schedule")
            elif g.status != 3:
                out["not_final"].append(label)
            elif (g.home, g.away) != (p.home, p.away):
                out["errors"].append(f"{label}: schedule now lists {g.away}@{g.home}")
            elif g.home_score == g.away_score:
                out["errors"].append(f"{label}: implausible final score {g.away_score}-{g.home_score}")
            else:
                store.save_result(game_id, str(g.game_date), g.home_score, g.away_score)
                out["updated"].append(f"{label} {g.away_score}-{g.home_score}")
    for e in out["errors"]:
        logger.warning("results: %s", e)
    return out
