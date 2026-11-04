"""Loads schedule and team-rating inputs from nba_api frames."""

from __future__ import annotations

import logging
from datetime import date, datetime

import pandas as pd
from nba_api.stats.static import teams as static_teams

from app.analysis.schedule import ScheduledGame
from app.analysis.team_ratings import RatingLine, TeamRatings, assign_net_ranks, build_team_ratings
from app.config import previous_season
from app.data.nba_client import DataUnavailableError, NBAClient

logger = logging.getLogger(__name__)

TRICODE_BY_ID = {t["id"]: t["abbreviation"] for t in static_teams.get_teams()}
NAME_BY_TRICODE = {t["abbreviation"]: t["full_name"] for t in static_teams.get_teams()}


def parse_schedule(df: pd.DataFrame) -> list[ScheduledGame]:
    games = []
    for r in df.itertuples(index=False):
        status = int(r.gameStatus)
        games.append(ScheduledGame(
            game_id=str(r.gameId),
            game_date=datetime.strptime(str(r.gameDate)[:10], "%m/%d/%Y").date(),
            home=r.homeTeam_teamTricode,
            away=r.awayTeam_teamTricode,
            arena_city=r.arenaCity or None,
            neutral=bool(r.isNeutral),
            status=status,
            home_score=int(r.homeTeam_score) if status == 3 else None,
            away_score=int(r.awayTeam_score) if status == 3 else None,
            tipoff_utc=r.gameDateTimeUTC or None,
        ))
    return games


def load_schedule(client: NBAClient, season: str) -> tuple[list[ScheduledGame], datetime]:
    res = client.schedule(season)
    return parse_schedule(res.frames[0]), res.fetched_at


def games_on(games: list[ScheduledGame], day: date) -> list[ScheduledGame]:
    return sorted((g for g in games if g.game_date == day and not g.is_preseason),
                  key=lambda g: (g.tipoff_utc or "", g.game_id))


def _rating_lines(df: pd.DataFrame) -> dict[str, RatingLine]:
    return {
        TRICODE_BY_ID[int(r.TEAM_ID)]: RatingLine(int(r.GP), float(r.OFF_RATING), float(r.DEF_RATING),
                                                  float(r.NET_RATING), float(r.PACE))
        for r in df.itertuples(index=False) if int(r.TEAM_ID) in TRICODE_BY_ID
    }


def load_team_ratings(client: NBAClient, season: str, blend_prior: bool = True
                      ) -> tuple[dict[str, TeamRatings], datetime, list[str]]:
    """Ratings for all 30 teams, keyed by tricode. Returns (ratings, data_as_of, missing)."""
    missing: list[str] = []
    season_res = client.team_stats(season, "Advanced")
    form_adv = client.team_stats(season, "Advanced", last_n_games=10)
    form_base = client.team_stats(season, "Base", last_n_games=10)
    fetched = [season_res.fetched_at, form_adv.fetched_at, form_base.fetched_at]

    current = _rating_lines(season_res.frames[0])
    form = _rating_lines(form_adv.frames[0])
    wl = {TRICODE_BY_ID[int(r.TEAM_ID)]: (int(r.W), int(r.L))
          for r in form_base.frames[0].itertuples(index=False) if int(r.TEAM_ID) in TRICODE_BY_ID}

    prior: dict[str, RatingLine] = {}
    if blend_prior:
        try:
            prior = _rating_lines(client.team_stats(previous_season(season), "Advanced").frames[0])
        except DataUnavailableError:
            missing.append(f"prior season {previous_season(season)} team ratings")

    ratings = {
        abbr: build_team_ratings(abbr, line, prior.get(abbr), form[abbr], *wl[abbr])
        for abbr, line in current.items()
    }
    if len(ratings) != 30:
        missing.append(f"team ratings: got {len(ratings)} teams, expected 30")
    assign_net_ranks(list(ratings.values()))
    for m in missing:
        logger.warning("missing %s", m)
    return ratings, min(fetched), missing
