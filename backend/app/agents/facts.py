"""Assemble every number the agents may cite into one FACTS document.

Agents only see this document. Everything in it is computed by the analysis modules; the LLM
layer adds no numbers of its own (checked afterwards by agents.grounding).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from app.analysis.depth import DepthReport, analyze_depth
from app.analysis.injuries import InjuryImpact, injury_impact
from app.analysis.schedule import ScheduledGame, rest_advantage, schedule_context
from app.analysis.team_ratings import matchup_edges
from app.config import previous_season, season_for
from app.data.game_data import NAME_BY_TRICODE, TRICODE_BY_ID, games_on, load_schedule, load_team_ratings
from app.data.injury_report import load_latest_injury_report
from app.data.nba_client import DataUnavailableError, NBAClient
from app.data.team_data import load_team_depth_inputs
from app.model.win_prob import TeamModelInputs, win_probability

logger = logging.getLogger(__name__)

STYLE_FIELDS = ("EFG_PCT", "FTA_RATE", "TM_TOV_PCT", "OREB_PCT",
                "OPP_EFG_PCT", "OPP_FTA_RATE", "OPP_TOV_PCT", "OPP_OREB_PCT")


@dataclass
class GameFacts:
    game_id: str
    date_et: str
    home: str
    away: str
    facts: dict                                # the document agents see
    depth: dict[str, DepthReport]              # kept for the UI's depth chart
    injuries: dict[str, InjuryImpact]
    missing: list[str] = field(default_factory=list)


def head_to_head(home: str, away: str, games: list[ScheduledGame], before: date) -> list[dict]:
    """Completed meetings between the two teams before `before`, most recent first."""
    meetings = [g for g in games
                if {g.home, g.away} == {home, away} and g.status == 3 and g.game_date < before
                and not g.is_preseason]
    return [
        {"date": str(g.game_date), "home": g.home, "away": g.away,
         "home_score": g.home_score, "away_score": g.away_score,
         "winner": g.home if g.home_score > g.away_score else g.away}
        for g in sorted(meetings, key=lambda g: g.game_date, reverse=True)
    ]


def _style(client: NBAClient, season: str) -> dict[str, dict]:
    df = client.team_stats(season, "Four Factors").frames[0]
    return {TRICODE_BY_ID[int(r["TEAM_ID"])]: {k.lower(): round(float(r[k]), 3) for k in STYLE_FIELDS}
            for _, r in df.iterrows() if int(r["TEAM_ID"]) in TRICODE_BY_ID}


def _depth_summary(d: DepthReport) -> dict:
    return {
        "depth_score": d.depth_score,
        "components": d.components,
        "starters_avg_rating": d.starters_avg_rating,
        "bench_avg_rating": d.bench_avg_rating,
        "drop_off": d.drop_off,
        "bench_net_rating": d.bench_net_rating,
        "rotation_minutes_share": d.rotation_minutes_share,
        "rotation": [{"name": r.name, "role": r.role, "mpg": r.mpg, "rating": r.rating,
                      "confidence": r.confidence_label} for r in d.rotation],
        "biggest_absence_impacts": [
            {"player": a.name, "replacement": a.replacement_name, "delta": a.delta}
            for a in sorted(d.absences, key=lambda a: a.delta)[:3]
        ],
        "positions_without_backup": [c.position for c in d.coverage if not c.has_backup],
        "warnings": d.warnings,
    }


def _injury_summary(i: InjuryImpact) -> dict:
    return {
        "report_time_et": i.report_time,
        "team_submitted_report": i.submitted,
        "listed": [{"player": p.name, "status": p.status, "reason": p.reason, "in_rotation": p.in_rotation,
                    "mpg": p.mpg, "rating": p.rating} for p in i.listed],
        "no_games_this_season": i.unmatched,
        "team_rating_full": i.team_rating_full,
        "team_rating_expected": i.team_rating_expected,
        "team_rating_worst": i.team_rating_worst,
        "expected_delta": i.expected_delta,
        "worst_delta": i.worst_delta,
        "rotation_out": i.rotation_out,
        "rotation_questionable": i.rotation_questionable,
        "notes": i.notes,
    }


def find_game(games: list[ScheduledGame], day: date, home: str, away: str) -> ScheduledGame:
    game = next((g for g in games_on(games, day) if g.home == home and g.away == away), None)
    if game is None:
        raise ValueError(f"No {away}@{home} game on {day} (ET)")
    return game


def build_game_facts(client: NBAClient, home: str, away: str, day: date) -> GameFacts:
    season = season_for(day)
    missing: list[str] = []

    schedule, schedule_as_of = load_schedule(client, season)
    game = find_game(schedule, day, home, away)
    ratings, ratings_as_of, rating_missing = load_team_ratings(client, season)
    missing += rating_missing
    report, report_url = load_latest_injury_report(client, season)
    if report is None:
        missing.append("injury report")

    try:
        style = _style(client, season)
    except DataUnavailableError:
        style = {}
        missing.append("four factors (style)")
    try:
        prior_schedule, _ = load_schedule(client, previous_season(season))
    except DataUnavailableError:
        prior_schedule = []
        missing.append(f"{previous_season(season)} schedule (head-to-head)")

    matchup = f"{away}@{home}"
    teams: dict[str, dict] = {}
    depth: dict[str, DepthReport] = {}
    injuries: dict[str, InjuryImpact] = {}
    sched_ctx = {}
    for abbr in (home, away):
        inputs = load_team_depth_inputs(client, abbr, season)
        missing += [f"{abbr}: {m}" for m in inputs.missing]
        depth[abbr] = analyze_depth(abbr, season, inputs.players, inputs.bench_net_rating)
        injuries[abbr] = injury_impact(NAME_BY_TRICODE[abbr], inputs.players, report, matchup)
        sched_ctx[abbr] = schedule_context(abbr, game, schedule)
        teams[abbr] = {
            "name": NAME_BY_TRICODE[abbr],
            "ratings": ratings[abbr].to_dict(),
            "style": style.get(abbr),
            "depth": _depth_summary(depth[abbr]),
            "injuries": _injury_summary(injuries[abbr]),
            "schedule": sched_ctx[abbr].to_dict(),
        }

    model = win_probability(
        *(TeamModelInputs(
            net_rating=ratings[t].net_rating, pace=ratings[t].pace,
            injury_expected_delta=injuries[t].expected_delta,
            rotation_minutes_share=depth[t].rotation_minutes_share,
            fatigue_index=sched_ctx[t].fatigue_index,
            off_rating=ratings[t].off_rating, def_rating=ratings[t].def_rating,
        ) for t in (home, away))
    )

    facts = {
        "game": {"game_id": game.game_id, "date_et": str(day), "matchup": matchup,
                 "home": home, "away": away, "tipoff_utc": game.tipoff_utc},
        "data_as_of": {
            "schedule_utc": schedule_as_of.isoformat(timespec="minutes"),
            "ratings_utc": ratings_as_of.isoformat(timespec="minutes"),
            "injury_report_et": report.report_time if report else None,
            "injury_report_url": report_url,
            "built_utc": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        },
        "teams": teams,
        "edges_home_minus_away": matchup_edges(ratings[home], ratings[away])
                                 | rest_advantage(sched_ctx[home], sched_ctx[away]),
        "head_to_head": {
            "this_season": head_to_head(home, away, schedule, day),
            "last_season": head_to_head(home, away, prior_schedule, day),
        },
        "model": model.to_dict() | {"home_win_pct": round(model.home_win_prob * 100, 1),
                                    "away_win_pct": round((1 - model.home_win_prob) * 100, 1)},
        "missing_data": missing,
    }
    return GameFacts(game.game_id, str(day), home, away, facts, depth, injuries, missing)
