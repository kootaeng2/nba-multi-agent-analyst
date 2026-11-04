"""Code-side win probability. The LLM agents interpret this; they never produce their own numbers.

    expected_margin (home) = (home_net_adj - away_net_adj) * expected_pace / 100
                             + HOME_COURT_POINTS
                             + FATIGUE_POINTS_PER_UNIT * (away_fatigue - home_fatigue)
    net_adj                = blended net rating
                             + INJURY_EFFECT_SCALE * PIE_TO_NET * injury_expected_delta * rotation_minutes_share
    P(home win)            = Phi(expected_margin / MARGIN_SIGMA)

Constants from scripts/calibrate.py (2024-25 and 2025-26 regular seasons, averaged):
  HOME_COURT_POINTS 1.69 / 1.73, PIE_TO_NET 9.34 / 9.25 (r=0.98), MARGIN_SIGMA 13.57 / 14.06.
The injury delta is a change in the *rotation's* minutes-weighted PIE, so it is scaled by the
rotation's share of team minutes to approximate the whole-team change.

Not calibrated yet (stage 4's prediction history is meant to tune these):
  INJURY_EFFECT_SCALE  Unscaled, losing Banchero + Suggs (ORL, 2026-11-01) came out at -10.7 points,
                       about twice public estimates for players of that level. PIE overstates a
                       single-player swap: a star's PIE is partly usage that flows to teammates when he
                       sits, the cross-team PIE->net slope is not a within-team effect, and the team's
                       current ratings already include games he missed. Halved until fitted.
  FATIGUE_POINTS_PER_UNIT  a back-to-back = 2 units ~ 1 point.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

HOME_COURT_POINTS = 1.7
PIE_TO_NET = 9.3
MARGIN_SIGMA = 13.8
FATIGUE_POINTS_PER_UNIT = 0.5
INJURY_EFFECT_SCALE = 0.5


@dataclass(frozen=True)
class TeamModelInputs:
    net_rating: float
    pace: float
    injury_expected_delta: float     # from injuries.injury_impact (rotation PIE points, <= 0)
    rotation_minutes_share: float    # from depth report
    fatigue_index: float


@dataclass
class WinProbability:
    home_win_prob: float
    expected_margin: float           # home minus away, points
    components: dict[str, float]     # margin contributions, points (sum == expected_margin)

    def to_dict(self) -> dict:
        return asdict(self)


def normal_cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def injury_net_adjustment(t: TeamModelInputs) -> float:
    return INJURY_EFFECT_SCALE * PIE_TO_NET * t.injury_expected_delta * t.rotation_minutes_share


def win_probability(home: TeamModelInputs, away: TeamModelInputs) -> WinProbability:
    pace = (home.pace + away.pace) / 2
    to_points = pace / 100
    components = {
        "rating": (home.net_rating - away.net_rating) * to_points,
        "injuries": (injury_net_adjustment(home) - injury_net_adjustment(away)) * to_points,
        "home_court": HOME_COURT_POINTS,
        "fatigue": FATIGUE_POINTS_PER_UNIT * (away.fatigue_index - home.fatigue_index),
    }
    margin = sum(components.values())
    return WinProbability(
        home_win_prob=round(normal_cdf(margin / MARGIN_SIGMA), 3),
        expected_margin=round(margin, 1),
        components={k: round(v, 2) for k, v in components.items()},
    )
