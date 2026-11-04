"""Turns raw nba_api frames into the inputs the analysis modules expect."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime

import pandas as pd
from nba_api.stats.static import teams as static_teams

from app.analysis.depth import PlayerSeason, blend_net_rating, blend_rating, parse_positions
from app.config import previous_season
from app.data.nba_client import DataUnavailableError, NBAClient

logger = logging.getLogger(__name__)


@dataclass
class TeamDepthInputs:
    team_id: int
    team_abbr: str
    team_name: str
    season: str
    players: list[PlayerSeason]
    bench_net_rating: float | None          # blended with prior season when available
    raw_bench_net_rating: float | None      # this season only
    data_as_of: datetime                    # oldest fetched_at among the sources used
    missing: list[str]                      # sources that could not be fetched


@dataclass
class PriorSeason:
    """Last season's per-player PIE and minutes, plus the team's bench net rating."""
    ratings: dict[int, float]       # player_id -> PIE x100
    minutes: dict[int, float]       # player_id -> total minutes
    bench_net_rating: float | None


def find_team(abbr: str) -> dict:
    team = static_teams.find_team_by_abbreviation(abbr.upper())
    if not team:
        raise ValueError(f"Unknown team abbreviation: {abbr}")
    return team


def build_players(roster: pd.DataFrame, base: pd.DataFrame, advanced: pd.DataFrame,
                  starts: pd.DataFrame | None, prior: PriorSeason | None = None) -> list[PlayerSeason]:
    """Join roster positions with season totals. Only players on the *current* roster are kept.

    With `prior`, each rating is shrunk toward last season's (see depth.blend_rating).
    """
    adv = advanced.set_index("PLAYER_ID")["PIE"]
    gs = starts.set_index("PLAYER_ID")["GP"] if starts is not None and not starts.empty else pd.Series(dtype=int)
    stats = base.set_index("PLAYER_ID")

    players = []
    for _, r in roster.iterrows():
        pid = int(r["PLAYER_ID"])
        if pid not in stats.index:
            continue  # on roster but hasn't played yet
        s = stats.loc[pid]
        minutes = float(s["MIN"])
        raw = float(adv.get(pid, 0.0)) * 100
        prior_rating = prior.ratings.get(pid) if prior else None
        rating = (blend_rating(raw, minutes, prior_rating, prior.minutes.get(pid, 0.0))
                  if prior else raw)
        players.append(PlayerSeason(
            player_id=pid,
            name=str(r["PLAYER"]),
            positions=parse_positions(r.get("POSITION")),
            games_played=int(s["GP"]),
            games_started=int(gs.get(pid, 0)),
            minutes=minutes,
            points=float(s["PTS"]),
            rating=rating,
            raw_rating=raw,
            prior_rating=prior_rating,
        ))
    return players


def _bench_row(client: NBAClient, season: str, team_id: int) -> tuple[pd.Series | None, datetime]:
    bench = client.team_stats(season, "Advanced", starter_bench="Bench")
    rows = bench.frames[0].loc[bench.frames[0]["TEAM_ID"] == team_id]
    return (rows.iloc[0] if not rows.empty else None), bench.fetched_at


def load_prior_season(client: NBAClient, season: str, team_id: int) -> PriorSeason:
    prev = previous_season(season)
    base = client.league_player_stats(prev, "Base").frames[0]
    adv = client.league_player_stats(prev, "Advanced").frames[0]
    bench_row, _ = _bench_row(client, prev, team_id)
    return PriorSeason(
        ratings={int(k): float(v) * 100 for k, v in zip(adv["PLAYER_ID"], adv["PIE"])},
        minutes={int(k): float(v) for k, v in zip(base["PLAYER_ID"], base["MIN"])},
        bench_net_rating=float(bench_row["NET_RATING"]) if bench_row is not None else None,
    )


def load_team_depth_inputs(client: NBAClient, abbr: str, season: str, blend_prior: bool = True) -> TeamDepthInputs:
    team = find_team(abbr)
    tid = team["id"]
    missing: list[str] = []

    roster = client.team_roster(tid, season)
    base = client.player_stats(tid, season, "Base")
    adv = client.player_stats(tid, season, "Advanced")
    fetched = [roster.fetched_at, base.fetched_at, adv.fetched_at]

    try:
        starts = client.player_stats(tid, season, "Base", starter_bench="Starters")
        starts_df = starts.frames[0]
        fetched.append(starts.fetched_at)
    except DataUnavailableError:
        starts_df = None
        missing.append("games started (Starters split)")

    raw_bench_net, bench_games = None, 0
    try:
        row, ts = _bench_row(client, season, tid)
        fetched.append(ts)
        if row is not None:
            raw_bench_net, bench_games = float(row["NET_RATING"]), int(row["GP"])
        else:
            missing.append("bench net rating (team not in Bench split)")
    except DataUnavailableError:
        missing.append("bench net rating")

    prior = None
    if blend_prior:
        try:
            prior = load_prior_season(client, season, tid)
        except DataUnavailableError:
            missing.append(f"prior season {previous_season(season)} (ratings not shrunk)")

    for m in missing:
        logger.warning("%s %s: missing %s", abbr, season, m)

    players = build_players(roster.frames[0], base.frames[0], adv.frames[0], starts_df, prior)
    bench_net = (blend_net_rating(raw_bench_net, bench_games, prior.bench_net_rating)
                 if prior else raw_bench_net)
    return TeamDepthInputs(
        team_id=tid, team_abbr=team["abbreviation"], team_name=team["full_name"], season=season,
        players=players, bench_net_rating=bench_net, raw_bench_net_rating=raw_bench_net,
        data_as_of=min(fetched), missing=missing,
    )
