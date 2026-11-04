import pytest

from app.analysis.depth import PRIOR_WEIGHT_GAMES
from app.analysis.team_ratings import RatingLine, assign_net_ranks, build_team_ratings, matchup_edges


def line(gp, off, dfn, pace=100.0):
    return RatingLine(gp, off, dfn, off - dfn, pace)


def test_blends_toward_prior_early_season():
    r = build_team_ratings("BOS", line(5, 120.0, 105.0), line(82, 115.0, 110.0), line(5, 120.0, 105.0), 4, 1)
    w = PRIOR_WEIGHT_GAMES
    assert r.off_rating == pytest.approx(round((5 * 120 + w * 115) / (5 + w), 1))
    assert r.net_rating == pytest.approx(r.off_rating - r.def_rating, abs=0.11)
    assert r.raw.net_rating == 15.0
    assert any("only 5 games" in n for n in r.notes)


def test_no_prior_uses_current():
    r = build_team_ratings("X", line(5, 110.0, 112.0), None, line(5, 110.0, 112.0), 2, 3)
    assert r.net_rating == -2.0
    assert any("no prior" in n for n in r.notes)


def test_ranks_and_edges():
    a = build_team_ratings("A", line(20, 118, 108, 102), None, line(10, 118, 110), 7, 3)
    b = build_team_ratings("B", line(20, 110, 112, 96), None, line(10, 110, 114), 4, 6)
    assign_net_ranks([b, a])
    assert (a.net_rank, b.net_rank) == (1, 2)
    e = matchup_edges(a, b)
    assert e["net_rating_diff"] == 12.0
    assert e["home_off_vs_away_def"] == 6.0
    assert e["expected_pace"] == 99.0
    assert e["form_net_diff"] == 12.0
