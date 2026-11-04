import pandas as pd

from app.config import season_for
from app.data.team_data import build_players


def test_season_for():
    from datetime import date
    assert season_for(date(2026, 11, 2)) == "2026-27"
    assert season_for(date(2027, 3, 1)) == "2026-27"
    assert season_for(date(2027, 9, 30)) == "2026-27"
    assert season_for(date(2027, 10, 1)) == "2027-28"


def test_build_players_joins_and_filters_to_roster():
    roster = pd.DataFrame({"PLAYER_ID": [1, 2, 3], "PLAYER": ["A", "B", "C"], "POSITION": ["G", "F-C", "C"]})
    base = pd.DataFrame({"PLAYER_ID": [1, 2, 4], "GP": [5, 4, 5], "MIN": [150.0, 80.0, 100.0],
                         "PTS": [100, 30, 40]})
    adv = pd.DataFrame({"PLAYER_ID": [1, 2, 4], "PIE": [0.15, 0.09, 0.1]})
    starts = pd.DataFrame({"PLAYER_ID": [1], "GP": [5]})

    players = build_players(roster, base, adv, starts)
    by_id = {p.player_id: p for p in players}
    assert set(by_id) == {1, 2}            # 3 hasn't played, 4 is no longer on the roster
    assert by_id[1].rating == 15.0
    assert by_id[1].games_started == 5
    assert by_id[2].games_started == 0
    assert by_id[2].positions == {"F", "C"}


def test_build_players_without_starts_split():
    roster = pd.DataFrame({"PLAYER_ID": [1], "PLAYER": ["A"], "POSITION": ["G"]})
    base = pd.DataFrame({"PLAYER_ID": [1], "GP": [5], "MIN": [150.0], "PTS": [100]})
    adv = pd.DataFrame({"PLAYER_ID": [1], "PIE": [0.15]})
    assert build_players(roster, base, adv, None)[0].games_started == 0


def test_build_players_blends_with_prior():
    from app.data.team_data import PriorSeason
    roster = pd.DataFrame({"PLAYER_ID": [1, 2], "PLAYER": ["Vet", "Rookie"], "POSITION": ["G", "F"]})
    base = pd.DataFrame({"PLAYER_ID": [1, 2], "GP": [5, 5], "MIN": [100.0, 100.0], "PTS": [50, 20]})
    adv = pd.DataFrame({"PLAYER_ID": [1, 2], "PIE": [0.20, 0.20]})
    prior = PriorSeason(ratings={1: 10.0}, minutes={1: 2000.0}, bench_net_rating=None)

    vet, rookie = build_players(roster, base, adv, None, prior)
    assert vet.raw_rating == 20.0 and vet.prior_rating == 10.0
    assert vet.rating == (100 * 20 + 300 * 10) / 400
    assert rookie.prior_rating is None
    assert rookie.rating == (100 * 20 + 100 * 8.0) / 200


def test_previous_season():
    from app.config import previous_season
    assert previous_season("2026-27") == "2025-26"
    assert previous_season("2000-01") == "1999-00"


def test_parse_schedule():
    from app.data.game_data import games_on, parse_schedule
    from datetime import date
    df = pd.DataFrame([
        {"gameId": "0022600154", "gameDate": "11/01/2026 00:00:00", "homeTeam_teamTricode": "ORL",
         "awayTeam_teamTricode": "BOS", "arenaCity": "Orlando", "isNeutral": False, "gameStatus": 1,
         "homeTeam_score": 0, "awayTeam_score": 0, "gameDateTimeUTC": "2026-11-01T20:30:00Z"},
        {"gameId": "0022600100", "gameDate": "10/30/2026 00:00:00", "homeTeam_teamTricode": "BOS",
         "awayTeam_teamTricode": "NYK", "arenaCity": "Boston", "isNeutral": False, "gameStatus": 3,
         "homeTeam_score": 110, "awayTeam_score": 101, "gameDateTimeUTC": "2026-10-30T23:30:00Z"},
        {"gameId": "0012600001", "gameDate": "11/01/2026 00:00:00", "homeTeam_teamTricode": "MIA",
         "awayTeam_teamTricode": "TOR", "arenaCity": "Miami", "isNeutral": False, "gameStatus": 1,
         "homeTeam_score": 0, "awayTeam_score": 0, "gameDateTimeUTC": "2026-11-01T23:00:00Z"},
    ])
    games = parse_schedule(df)
    assert games[1].home_score == 110 and games[0].home_score is None
    today = games_on(games, date(2026, 11, 1))
    assert [x.game_id for x in today] == ["0022600154"]  # preseason excluded
