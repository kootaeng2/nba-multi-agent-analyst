import pytest

from app.analysis.depth import PlayerSeason, parse_positions
from app.analysis.injuries import (
    COLUMNS,
    InjuryEntry,
    InjuryReport,
    flip_name,
    injury_impact,
    name_key,
    parse_report_pages,
    remove_players,
)
from app.data.injury_report import dt_to_stamp, latest_listed_stamp, stamp_to_dt


def w(col, top, text):
    return {"x0": COLUMNS[col] + 1, "top": top, "text": text}


# Mirrors the real PDF layout: group cells only on the first row, reasons wrapping around rows.
PAGE1 = [
    w("matchup", 45.5, "Injury Report: 11/01/26 10:30 AM"),
    w("game_date", 107.7, "Game Date"), w("game_time", 107.7, "Game Time"), w("matchup", 107.7, "Matchup"),
    w("team", 107.7, "Team"), w("player", 107.7, "Player Name"), w("status", 107.7, "Current Status"),
    w("reason", 107.7, "Reason"),
    w("game_date", 128.9, "11/01/2026"), w("game_time", 128.9, "03:30 (ET)"), w("matchup", 128.9, "BOS@ORL"),
    w("team", 128.9, "Boston Celtics"), w("player", 128.9, "Carter, Devin"), w("status", 128.9, "Out"),
    w("reason", 128.9, "Injury/Illness - Illness"),
    w("player", 151.0, "Robinson, Mitchell"), w("status", 151.0, "Out"), w("reason", 151.0, "Rest"),
    w("reason", 174.0, "Injury/Illness - Right Low Grade High"),
    w("team", 181.0, "Orlando Magic"), w("player", 181.0, "Banchero, Paolo"), w("status", 181.0, "Out"),
    w("reason", 188.1, "Ankle Sprain"),
    w("player", 205.0, "Suggs, Jalen"), w("status", 205.0, "Questionable"), w("reason", 205.0, "Knee"),
    w("player", 538.1, "Page 1 of 2"),
]
PAGE2 = [
    w("team", 83.6, "Golden State Warriors"), w("reason", 83.6, "NOT YET SUBMITTED"),
    w("matchup", 106.6, "TOR@LAC"), w("team", 106.6, "LA Clippers"), w("reason", 106.6, "NOT YET SUBMITTED"),
]


@pytest.fixture
def report():
    return parse_report_pages([PAGE1, PAGE2])


def test_parse_header_and_entries(report):
    assert report.report_time == "11/01/26 10:30 AM"
    assert [e.player for e in report.entries] == ["Devin Carter", "Mitchell Robinson", "Paolo Banchero", "Jalen Suggs"]
    assert all(e.matchup == "BOS@ORL" and e.game_date == "11/01/2026" for e in report.entries)
    assert [e.team for e in report.entries] == ["Boston Celtics"] * 2 + ["Orlando Magic"] * 2


def test_wrapped_reason_attaches_to_nearest_row(report):
    banchero = report.entries[2]
    assert banchero.reason == "Injury/Illness-Right Low Grade High Ankle Sprain"
    assert report.entries[1].reason == "Rest"


def test_not_submitted_tracked_per_matchup_and_alias(report):
    # GSW carries matchup context from page 1 (continuation); LA Clippers is mapped to the nba_api name.
    assert ("TOR@LAC", "Los Angeles Clippers") in report.not_submitted
    assert all(team != "Boston Celtics" for _, team in report.not_submitted)


def test_flip_name_and_name_key():
    assert flip_name("Harper Jr., Ron") == "Ron Harper Jr."
    assert flip_name("Nene") == "Nene"
    assert name_key("Nikola Vučević") == name_key("nikola vucevic")
    assert name_key("Ron Harper Jr.") == name_key("Ron Harper Jr")
    assert name_key("Jimmy Butler III") == name_key("Jimmy Butler")
    assert name_key("Kristaps Porziņģis") == name_key("Kristaps Porzingis")


def p(pid, name, rating, mpg, gs=True, pos="G", gp=10):
    return PlayerSeason(pid, name, parse_positions(pos), gp, gp if gs else 0, mpg * gp, mpg * gp / 2, rating)


@pytest.fixture
def magic():
    return [
        p(1, "Paolo Banchero", 15.0, 34, pos="F"),
        p(2, "Franz Wagner", 13.0, 34, pos="F"),
        p(3, "Jalen Suggs", 10.0, 32, pos="G"),
        p(4, "Desmond Bane", 10.0, 33, pos="G"),
        p(5, "Wendell Carter Jr.", 11.0, 30, pos="C"),
        p(6, "Tristan da Silva", 8.0, 25, gs=False, pos="F"),
        p(7, "Anthony Black", 9.0, 22, gs=False, pos="G"),
        p(8, "Jamal Cain", 7.0, 14, gs=False, pos="F"),
        p(9, "Jase Richardson", 7.0, 12, gs=False, pos="G"),
    ]


def make_report(entries, not_submitted=()):
    return InjuryReport("11/01/26 10:30 AM", entries, list(not_submitted))


def entry(player, status, team="Orlando Magic", matchup="BOS@ORL"):
    return InjuryEntry("11/01/2026", "03:30 (ET)", matchup, team, player, status, "x")


def test_injury_impact_expected_vs_worst(magic):
    rep = make_report([entry("Paolo Banchero", "Out"), entry("Jalen Suggs", "Questionable"),
                       entry("Two Way Guy", "Out")])
    imp = injury_impact("Orlando Magic", magic, rep, "BOS@ORL")
    assert imp.rotation_out == 1 and imp.rotation_questionable == 1
    assert imp.expected_delta < 0
    assert imp.worst_delta < imp.expected_delta
    assert imp.unmatched == ["Two Way Guy (Out)"]
    assert imp.submitted


def test_injury_impact_ignores_other_matchups(magic):
    rep = make_report([entry("Paolo Banchero", "Out", matchup="ORL@MIA")])
    imp = injury_impact("Orlando Magic", magic, rep, "BOS@ORL")
    assert imp.listed == [] and imp.expected_delta == 0.0


def test_injury_impact_not_submitted_flag(magic):
    rep = make_report([], not_submitted=[("BOS@ORL", "Orlando Magic")])
    assert not injury_impact("Orlando Magic", magic, rep, "BOS@ORL").submitted


def test_injury_impact_without_report(magic):
    imp = injury_impact("Orlando Magic", magic, None, "BOS@ORL")
    assert imp.report_time is None and imp.expected_delta == 0.0 and imp.notes


def test_remove_players_uses_distinct_replacements(magic):
    rotation = magic[:7]
    # Two guards out: Cain/Richardson are the only bench options, each used once.
    both = remove_players(rotation, magic, {3, 4})
    one = remove_players(rotation, magic, {3})
    assert both < one < remove_players(rotation, magic, set())


def test_report_stamps():
    html = '<a href="https://x/Injury-Report_2026-11-01_09_45AM.pdf"> <a href="https://x/Injury-Report_2026-11-01_01_00PM.pdf">'
    assert latest_listed_stamp(html) == "2026-11-01_01_00PM"
    assert latest_listed_stamp("nothing") is None
    assert dt_to_stamp(stamp_to_dt("2026-11-01_01_00PM")) == "2026-11-01_01_00PM"
