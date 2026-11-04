"""Schedule / fatigue context for one team going into one game. Pure functions only.

Definitions (all computed against regular-season + postseason games; preseason ignored):
  rest_days        full days off before this game (0 = back-to-back). None for the season opener.
  games_last_7     games played in the 7 days before this game (excluding this one)
  three_in_four    this is the team's 3rd game within 4 days
  road_trip_game   1-based index of this game within the current consecutive-away stretch (0 = home)
  travel_km        great-circle distance from the previous game's city to this game's city
  tz_shift         hours of time-zone change since the previous game (+ = moved east)
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date

from app.data.arenas import location_for

# A team's fatigue index is a simple additive score used by the schedule analyst.
FATIGUE_WEIGHTS = {
    "back_to_back": 2.0,
    "three_in_four": 1.0,
    "per_1000_km": 0.5,       # per 1000 km travelled into this game
    "per_tz_hour": 0.3,       # per hour of time-zone change
    "road_trip_4plus": 1.0,   # 4th or later game of a road trip
}


@dataclass(frozen=True)
class ScheduledGame:
    game_id: str
    game_date: date               # US Eastern date
    home: str                     # tricode
    away: str
    arena_city: str | None = None
    neutral: bool = False
    status: int = 1               # 1 = scheduled, 2 = live, 3 = final
    home_score: int | None = None
    away_score: int | None = None
    tipoff_utc: str | None = None

    @property
    def is_preseason(self) -> bool:
        return self.game_id.startswith("001")

    def involves(self, team: str) -> bool:
        return team in (self.home, self.away)


@dataclass
class ScheduleContext:
    team: str
    game_id: str
    is_home: bool
    previous_game_id: str | None
    rest_days: int | None
    back_to_back: bool
    games_last_7: int
    three_in_four: bool
    road_trip_game: int
    travel_km: float | None
    tz_shift: int | None
    fatigue_index: float
    notes: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def team_games(team: str, games: list[ScheduledGame]) -> list[ScheduledGame]:
    """Team's non-preseason games in date order."""
    return sorted((g for g in games if g.involves(team) and not g.is_preseason), key=lambda g: g.game_date)


def fatigue_index(back_to_back: bool, three_in_four: bool, travel_km: float | None,
                  tz_shift: int | None, road_trip_game: int) -> float:
    w = FATIGUE_WEIGHTS
    score = (w["back_to_back"] * back_to_back
             + w["three_in_four"] * three_in_four
             + w["per_1000_km"] * (travel_km or 0.0) / 1000
             + w["per_tz_hour"] * abs(tz_shift or 0)
             + w["road_trip_4plus"] * (road_trip_game >= 4))
    return round(score, 2)


def schedule_context(team: str, target: ScheduledGame, games: list[ScheduledGame]) -> ScheduleContext:
    if not target.involves(team):
        raise ValueError(f"{team} does not play in game {target.game_id}")
    notes: list[str] = []
    mine = team_games(team, games)
    prior = [g for g in mine if g.game_date < target.game_date]
    prev = prior[-1] if prior else None

    rest_days = (target.game_date - prev.game_date).days - 1 if prev else None
    b2b = rest_days == 0
    games_last_7 = sum(1 for g in prior if (target.game_date - g.game_date).days <= 7)
    three_in_four = sum(1 for g in prior if (target.game_date - g.game_date).days <= 3) >= 2

    is_home = target.home == team and not target.neutral
    road_trip_game = 0
    if not is_home:
        road_trip_game = 1
        for g in reversed(prior):
            if g.home == team and not g.neutral:
                break
            road_trip_game += 1

    travel_km = tz_shift = None
    if prev:
        here = location_for(target.home, target.arena_city, target.neutral)
        there = location_for(prev.home, prev.arena_city, prev.neutral)
        if here and there:
            travel_km = round(haversine_km(there[:2], here[:2]), 0)
            tz_shift = here[2] - there[2]
        else:
            notes.append("unknown arena location; travel not computed")
    else:
        notes.append("season opener; no rest/travel context")

    return ScheduleContext(
        team=team, game_id=target.game_id, is_home=is_home,
        previous_game_id=prev.game_id if prev else None,
        rest_days=rest_days, back_to_back=b2b, games_last_7=games_last_7, three_in_four=three_in_four,
        road_trip_game=road_trip_game, travel_km=travel_km, tz_shift=tz_shift,
        fatigue_index=fatigue_index(b2b, three_in_four, travel_km, tz_shift, road_trip_game),
        notes=notes,
    )


def rest_advantage(home: ScheduleContext, away: ScheduleContext) -> dict:
    """Home-minus-away differences. Positive rest_diff / negative fatigue_diff favour home."""
    rest_diff = (None if home.rest_days is None or away.rest_days is None
                 else home.rest_days - away.rest_days)
    return {
        "rest_diff": rest_diff,
        "fatigue_diff": round(home.fatigue_index - away.fatigue_index, 2),
    }
