from datetime import date

import pytest

from app.analysis.schedule import (
    FATIGUE_WEIGHTS,
    ScheduledGame,
    haversine_km,
    rest_advantage,
    schedule_context,
)


def g(gid, d, home, away, **kw):
    return ScheduledGame(game_id=gid, game_date=date(2026, 11, d), home=home, away=away, **kw)


@pytest.fixture
def games():
    return [
        g("0012600001", 1, "BOS", "NYK"),      # preseason, ignored
        g("0022600001", 3, "BOS", "MIA"),      # BOS home
        g("0022600002", 5, "NYK", "BOS"),      # BOS @ NYK
        g("0022600003", 6, "PHI", "BOS"),      # BOS @ PHI (b2b)
        g("0022600004", 7, "LAL", "BOS"),      # BOS @ LAL (b2b, 3-in-4 ... 3rd road game)
        g("0022600005", 9, "GSW", "BOS"),      # 4th road game
        g("0022600006", 9, "MIA", "ORL"),
    ]


def test_haversine_known_distance():
    # Boston -> Los Angeles is ~4,170 km great-circle.
    assert haversine_km((42.366, -71.062), (34.043, -118.267)) == pytest.approx(4170, rel=0.02)


def test_season_opener_has_no_rest_context(games):
    ctx = schedule_context("BOS", games[1], games)
    assert ctx.rest_days is None and not ctx.back_to_back
    assert ctx.travel_km is None
    assert ctx.is_home and ctx.road_trip_game == 0


def test_preseason_games_are_ignored(games):
    assert schedule_context("BOS", games[1], games).previous_game_id is None


def test_three_in_four_false_with_spaced_games():
    games = [g("0022600001", 1, "BOS", "MIA"), g("0022600002", 3, "BOS", "NYK"), g("0022600003", 5, "BOS", "ORL")]
    assert not schedule_context("BOS", games[2], games).three_in_four  # Nov 1, 3, 5 = 3 in 5 days


def test_back_to_back_and_three_in_four(games):
    phi = schedule_context("BOS", games[3], games)
    assert phi.rest_days == 0 and phi.back_to_back
    assert phi.three_in_four  # Nov 3, 5, 6 = 3 games in 4 days

    lal = schedule_context("BOS", games[4], games)
    assert lal.back_to_back and lal.three_in_four  # Nov 5, 6, 7
    assert lal.road_trip_game == 3
    assert lal.tz_shift == -3  # Eastern -> Pacific
    assert lal.travel_km == pytest.approx(3850, rel=0.03)


def test_road_trip_counter_and_fatigue(games):
    gsw = schedule_context("BOS", games[5], games)
    assert gsw.rest_days == 1 and gsw.road_trip_game == 4
    assert gsw.three_in_four  # Nov 6, 7, 9
    expected = (FATIGUE_WEIGHTS["per_1000_km"] * gsw.travel_km / 1000 + FATIGUE_WEIGHTS["road_trip_4plus"]
                + FATIGUE_WEIGHTS["three_in_four"])
    assert gsw.fatigue_index == pytest.approx(expected, abs=0.01)


def test_games_last_7(games):
    assert schedule_context("BOS", games[5], games).games_last_7 == 4  # Nov 3, 5, 6, 7


def test_neutral_site_uses_arena_city():
    games = [g("0022600010", 1, "BOS", "MIA"),
             g("0022600011", 4, "BOS", "ORL", arena_city="Mexico City", neutral=True)]
    ctx = schedule_context("BOS", games[1], games)
    assert not ctx.is_home and ctx.road_trip_game == 1
    assert ctx.travel_km == pytest.approx(3700, rel=0.05)


def test_unknown_neutral_city_noted():
    games = [g("0022600010", 1, "BOS", "MIA"),
             g("0022600011", 4, "BOS", "ORL", arena_city="Atlantis", neutral=True)]
    ctx = schedule_context("BOS", games[1], games)
    assert ctx.travel_km is None and ctx.notes


def test_wrong_team_raises(games):
    with pytest.raises(ValueError):
        schedule_context("DEN", games[1], games)


def test_rest_advantage(games):
    home = schedule_context("MIA", games[6], games)   # MIA last played Nov 3 -> 5 days rest
    away = schedule_context("ORL", games[6], games)   # ORL opener
    adv = rest_advantage(home, away)
    assert adv["rest_diff"] is None
    assert adv["fatigue_diff"] == pytest.approx(home.fatigue_index - away.fatigue_index)
