"""Derive the win-probability model constants from a completed season.

    python scripts/calibrate.py --season 2025-26

Prints:
  HOME_COURT_POINTS   mean home margin over regular-season games
  PIE_TO_NET          net-rating points per 1.0 change in a team's minutes-weighted rotation PIE (x100)
                      = 5 x slope of team NET_RATING on team PIE (five players share the floor)
  MARGIN_SIGMA        std-dev of (actual margin - predicted margin) using season net ratings
                      (in-sample, so it slightly understates real out-of-sample error)
Paste the values into app/model/win_prob.py.
"""

from __future__ import annotations

import argparse
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.data.game_data import TRICODE_BY_ID, load_schedule  # noqa: E402
from app.data.nba_client import NBAClient  # noqa: E402


def linear_fit(xs: list[float], ys: list[float]) -> tuple[float, float, float]:
    """Least squares y = a + b x. Returns (a, b, r)."""
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = sum((y - my) ** 2 for y in ys)
    b = sxy / sxx
    return my - b * mx, b, sxy / (sxx * syy) ** 0.5


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--season", required=True)
    args = parser.parse_args()
    client = NBAClient()

    games, _ = load_schedule(client, args.season)
    finals = [g for g in games if g.game_id.startswith("002") and g.status == 3 and not g.neutral]
    margins = [g.home_score - g.away_score for g in finals]
    hca = statistics.fmean(margins)

    teams = client.team_stats(args.season, "Advanced").frames[0]
    net = {TRICODE_BY_ID[int(r.TEAM_ID)]: float(r.NET_RATING) for r in teams.itertuples()}
    pace = {TRICODE_BY_ID[int(r.TEAM_ID)]: float(r.PACE) for r in teams.itertuples()}
    _, slope, r = linear_fit([float(p) * 100 for p in teams["PIE"]], list(teams["NET_RATING"]))

    residuals = [
        (g.home_score - g.away_score)
        - ((net[g.home] - net[g.away]) * (pace[g.home] + pace[g.away]) / 200 + hca)
        for g in finals
    ]
    sigma = statistics.pstdev(residuals)

    print(f"season {args.season}: {len(finals)} regular-season games, {len(teams)} teams")
    print(f"HOME_COURT_POINTS = {hca:.2f}")
    print(f"PIE_TO_NET        = {5 * slope:.2f}   (team PIE slope {slope:.3f}, r={r:.3f})")
    print(f"MARGIN_SIGMA      = {sigma:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
