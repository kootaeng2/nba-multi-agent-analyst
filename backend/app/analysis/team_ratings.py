"""Team efficiency ratings and recent form. Pure functions only.

Season ORtg/DRtg/NetRtg/Pace come straight from stats.nba.com (per 100 possessions).
Early in the season they are shrunk toward last season the same way player PIE is:
    blended = (gp * current + PRIOR_WEIGHT_GAMES * prior) / (gp + PRIOR_WEIGHT_GAMES)
Recent form = last-10-games net rating and W-L, reported raw (it is meant to be noisy).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from app.analysis.depth import PRIOR_WEIGHT_GAMES

FORM_GAMES = 10


@dataclass(frozen=True)
class RatingLine:
    games: int
    off_rating: float
    def_rating: float
    net_rating: float
    pace: float


@dataclass
class TeamRatings:
    team: str
    games: int
    off_rating: float           # blended
    def_rating: float
    net_rating: float
    pace: float
    raw: RatingLine             # this season only
    prior: RatingLine | None    # last season
    form_games: int             # games in the recent-form window (< FORM_GAMES early in the season)
    form_net_rating: float
    form_wins: int
    form_losses: int
    net_rank: int | None = None  # 1 = best blended net rating in the league
    notes: list[str] | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _blend(cur: float, gp: int, prior: float | None) -> float:
    if prior is None:
        return cur
    return (gp * cur + PRIOR_WEIGHT_GAMES * prior) / (gp + PRIOR_WEIGHT_GAMES)


def build_team_ratings(team: str, season: RatingLine, prior: RatingLine | None,
                       form: RatingLine, form_wins: int, form_losses: int) -> TeamRatings:
    notes = []
    if prior is None:
        notes.append("no prior-season ratings; using this season only")
    if form.games < FORM_GAMES:
        notes.append(f"recent form covers only {form.games} games (same window as season)")
    # Recompute net from blended off/def so the three always agree.
    off = _blend(season.off_rating, season.games, prior.off_rating if prior else None)
    dfn = _blend(season.def_rating, season.games, prior.def_rating if prior else None)
    pace = _blend(season.pace, season.games, prior.pace if prior else None)
    return TeamRatings(
        team=team, games=season.games,
        off_rating=round(off, 1), def_rating=round(dfn, 1), net_rating=round(off - dfn, 1), pace=round(pace, 1),
        raw=season, prior=prior,
        form_games=form.games, form_net_rating=form.net_rating, form_wins=form_wins, form_losses=form_losses,
        notes=notes,
    )


def assign_net_ranks(ratings: list[TeamRatings]) -> None:
    for rank, r in enumerate(sorted(ratings, key=lambda r: r.net_rating, reverse=True), start=1):
        r.net_rank = rank


def matchup_edges(home: TeamRatings, away: TeamRatings) -> dict:
    """Home-minus-away rating gaps plus the pace both teams are likely to play at."""
    return {
        "net_rating_diff": round(home.net_rating - away.net_rating, 1),
        "home_off_vs_away_def": round(home.off_rating - away.def_rating, 1),
        "away_off_vs_home_def": round(away.off_rating - home.def_rating, 1),
        "expected_pace": round((home.pace + away.pace) / 2, 1),
        "form_net_diff": round(home.form_net_rating - away.form_net_rating, 1),
    }
