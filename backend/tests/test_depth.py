import pytest

from app.analysis import depth
from app.analysis.depth import (
    PlayerSeason,
    analyze_depth,
    confidence,
    depth_components,
    depth_score,
    minutes_weighted_rating,
    parse_positions,
    pick_replacement,
    select_rotation,
    simulate_absence,
)


def make(pid, rating, minutes=600.0, gp=20, gs=0, pos="G", points=None, name=None):
    return PlayerSeason(
        player_id=pid, name=name or f"P{pid}", positions=parse_positions(pos),
        games_played=gp, games_started=gs, minutes=minutes,
        points=points if points is not None else minutes / 2, rating=rating,
    )


@pytest.fixture
def team():
    # 5 starters, 2 rotation bench, 2 deep bench
    return [
        make(1, 16.0, 700, gs=20, pos="G"),
        make(2, 13.0, 680, gs=20, pos="G-F"),
        make(3, 12.0, 650, gs=20, pos="F"),
        make(4, 11.0, 640, gs=20, pos="F-C"),
        make(5, 10.0, 600, gs=20, pos="C"),
        make(6, 9.0, 450, pos="G"),
        make(7, 8.0, 400, pos="F"),
        make(8, 7.5, 200, pos="C"),
        make(9, 6.0, 10, gp=3, pos="G"),
    ]


def test_parse_positions():
    assert parse_positions("G-F") == {"G", "F"}
    assert parse_positions("c") == {"C"}
    assert parse_positions("") == frozenset()
    assert parse_positions(None) == frozenset()


def test_confidence_scales_with_minutes():
    assert confidence(make(1, 10, minutes=600)) == 1.0
    assert confidence(make(1, 10, minutes=150)) == 0.5
    assert confidence(make(1, 10, minutes=0, gp=0)) == 0.0


def test_select_rotation_uses_starts_then_minutes(team):
    starters, bench = select_rotation(team)
    assert [p.player_id for p in starters] == [1, 2, 3, 4, 5]
    assert [p.player_id for p in bench] == [6, 7]


def test_select_rotation_falls_back_to_minutes_without_starts():
    players = [make(i, 10, minutes=1000 - i * 50) for i in range(1, 9)]
    starters, bench = select_rotation(players)
    assert [p.player_id for p in starters] == [1, 2, 3, 4, 5]
    assert [p.player_id for p in bench] == [6, 7]


def test_select_rotation_keeps_star_who_missed_some_games(team):
    # Played 8 of 20 games at 34 mpg: fewer total minutes than anyone, but a full-strength starter.
    star = make(20, 15.0, minutes=272, gp=8, gs=8, pos="F")
    starters, _ = select_rotation(team + [star])
    assert 20 in {p.player_id for p in starters}


def test_select_rotation_drops_rarely_available_player(team):
    # 4 of 20 games is below ROTATION_MIN_GP_SHARE even at 35 mpg.
    starters, bench = select_rotation(team + [make(21, 15.0, minutes=140, gp=4, gs=4)])
    assert 21 not in {p.player_id for p in starters + bench}


def test_select_rotation_skips_players_without_games():
    players = [make(i, 10, minutes=500) for i in range(1, 8)] + [make(99, 30, minutes=0, gp=0, gs=0)]
    starters, bench = select_rotation(players)
    assert 99 not in {p.player_id for p in starters + bench}


def test_minutes_weighted_rating():
    a = make(1, 20.0, minutes=300, gp=10)  # 30 mpg
    b = make(2, 10.0, minutes=100, gp=10)  # 10 mpg
    assert minutes_weighted_rating([a, b]) == pytest.approx((20 * 30 + 10 * 10) / 40)
    assert minutes_weighted_rating([]) == 0.0


def test_pick_replacement_prefers_position_match(team):
    starters, bench = select_rotation(team)
    rotation = starters + bench
    center = team[4]
    repl, match = pick_replacement(center, rotation, team)
    assert repl.player_id == 8 and match


def test_pick_replacement_ignores_tiny_samples(team):
    rotation = team[:7]
    guard = team[0]
    # Player 9 is a guard but has < MIN_REPLACEMENT_MINUTES; player 8 (C) is the only eligible one.
    repl, match = pick_replacement(guard, rotation, team)
    assert repl.player_id == 8 and not match


def test_pick_replacement_skips_injured_rotation_calibre_player(team):
    rotation = team[:7]
    # A star who played only 5 games at 36 mpg: outside the rotation by total minutes, not bench depth.
    star_back_from_injury = make(10, 18.0, minutes=180, gp=5, pos="F")
    repl, _ = pick_replacement(team[6], rotation, team + [star_back_from_injury])
    assert repl.player_id != 10


def test_pick_replacement_keeps_healthy_high_minute_bench_player(team):
    # Rotation whose lightest member plays 10 mpg; a healthy 25-mpg backup C must stay eligible.
    rotation = team[:6] + [make(7, 8.0, minutes=200, gp=20, pos="F")]
    healthy_backup = make(11, 9.0, minutes=250, gp=10, pos="C")
    repl, match = pick_replacement(team[4], rotation, rotation + [healthy_backup])
    assert repl.player_id == 11 and match


def test_pick_replacement_none_when_pool_empty(team):
    rotation = team[:7]
    repl, match = pick_replacement(team[0], rotation, rotation)
    assert repl is None and not match


def test_simulate_absence_losing_star_hurts_more(team):
    rotation = team[:7]
    star = simulate_absence(team[0], rotation, team)
    role = simulate_absence(team[6], rotation, team)
    assert star.delta < role.delta < 0.5
    assert star.team_rating_before == pytest.approx(minutes_weighted_rating(rotation), abs=0.01)


def test_simulate_absence_uses_replacement_level_when_no_one_available(team):
    rotation = team[:7]
    sim = simulate_absence(team[0], rotation, rotation)
    assert sim.replacement_id is None
    assert sim.replacement_rating == depth.REPLACEMENT_LEVEL_RATING


def test_depth_components_bounds():
    from app.analysis.depth import PositionCoverage
    cov = [PositionCoverage(p, [], ["x"], True) for p in "GFC"]
    perfect = depth_components(drop_off=0.0, bench_avg=20.0, bench_net=50.0, worst_absence_delta=0.0, coverage=cov)
    assert all(v == 1.0 for v in perfect.values())
    assert depth_score(perfect) == 100.0

    cov_none = [PositionCoverage(p, [], [], False) for p in "GFC"]
    awful = depth_components(drop_off=20.0, bench_avg=0.0, bench_net=-50.0, worst_absence_delta=-10.0,
                             coverage=cov_none)
    assert all(v == 0.0 for v in awful.values())
    assert depth_score(awful) == 0.0


def test_depth_weights_sum_to_one():
    assert sum(depth.DEPTH_WEIGHTS.values()) == pytest.approx(1.0)


def test_analyze_depth_end_to_end(team):
    report = analyze_depth("TST", "2026-27", team, bench_net_rating=2.0)
    assert len(report.rotation) == 7
    assert report.starters_avg_rating == pytest.approx(12.4)
    assert report.bench_avg_rating == pytest.approx(8.5)
    assert report.drop_off == pytest.approx(3.9)
    assert 0 < report.rotation_minutes_share < 1
    assert 0 <= report.depth_score <= 100
    assert {c.position for c in report.coverage} == {"G", "F", "C"}
    assert len(report.absences) == 7


def test_deeper_team_scores_higher(team):
    deep = [make(p.player_id, p.rating + (3.0 if p.player_id in (6, 7) else 0), p.minutes, p.games_played,
                 p.games_started, "-".join(sorted(p.positions))) for p in team]
    assert analyze_depth("D", "s", deep, 2.0).depth_score > analyze_depth("T", "s", team, 2.0).depth_score


def test_analyze_depth_warns_on_missing_bench_net(team):
    report = analyze_depth("TST", "2026-27", team, bench_net_rating=None)
    assert report.components["bench_net"] == 0.5
    assert any("bench net" in w for w in report.warnings)


def test_analyze_depth_requires_five_players():
    with pytest.raises(ValueError):
        analyze_depth("TST", "s", [make(i, 10) for i in range(4)])


def test_blend_rating_shrinks_small_samples_toward_prior():
    from app.analysis.depth import blend_rating
    # 50 current minutes at 20 vs 1000 prior minutes at 10 -> weight capped at 300.
    assert blend_rating(20.0, 50.0, 10.0, 1000.0) == pytest.approx((50 * 20 + 300 * 10) / 350)
    # Prior weight is capped by actual prior minutes.
    assert blend_rating(20.0, 100.0, 10.0, 100.0) == pytest.approx(15.0)


def test_blend_rating_fades_with_minutes():
    from app.analysis.depth import blend_rating
    early = blend_rating(15.0, 100.0, 10.0, 2000.0)
    late = blend_rating(15.0, 2000.0, 10.0, 2000.0)
    assert 10.0 < early < late < 15.0


def test_blend_rating_without_prior_uses_fringe_level():
    from app.analysis.depth import blend_rating
    assert blend_rating(30.0, 0.0, None) == depth.NO_PRIOR_RATING
    assert blend_rating(30.0, 100.0, None) == pytest.approx((100 * 30 + 100 * depth.NO_PRIOR_RATING) / 200)


def test_blend_net_rating():
    from app.analysis.depth import blend_net_rating
    assert blend_net_rating(10.0, 5, 0.0) == pytest.approx(10 * 5 / 15)
    assert blend_net_rating(None, 0, 3.0) == 3.0
    assert blend_net_rating(4.0, 5, None) == 4.0


def test_simulate_absence_penalizes_out_of_position_replacement(team):
    rotation = team[:7]
    # Only eligible replacement for the guard is player 8 (C, rating 7.5).
    sim = simulate_absence(team[0], rotation, team)
    assert not sim.positional_match
    assert sim.mismatch_penalty == depth.POSITION_MISMATCH_PENALTY
    assert sim.replacement_rating == pytest.approx(7.5 - depth.POSITION_MISMATCH_PENALTY)

    matched = simulate_absence(team[4], rotation, team)  # C -> C
    assert matched.positional_match and matched.mismatch_penalty == 0.0


def test_simulate_absence_never_improves_team():
    starters = [make(i, 12.0, 600, gs=20, pos="F") for i in range(1, 6)]
    bench = [make(6, 9.0, 400, pos="G"), make(7, 8.0, 380, pos="F")]
    better_backup = make(8, 14.0, 200, pos="F")  # PIE says he's better than the guy he replaces
    sim = simulate_absence(bench[1], starters + bench, starters + bench + [better_backup])
    assert sim.capped
    assert sim.replacement_rating == 8.0
    assert sim.delta == 0.0


def test_report_values_are_rounded_for_display(team):
    # Blended bench net ratings are long floats; the report (and the agents reading it) get 1 decimal.
    report = analyze_depth("TST", "s", team, bench_net_rating=4.229411764705882)
    assert report.bench_net_rating == 4.2
