"""Score stored predictions against real results. Pure functions: no I/O.

One prediction per game counts: the last one made (all stored ones predate tip-off).
A game moved to another date after we predicted it is excluded; its inputs no longer apply.
"""

from __future__ import annotations

import math
from typing import Iterable

from app.db.store import GameResult, Prediction, parse_utc

MIN_MEANINGFUL_GAMES = 30
CALIBRATION_EDGES = (0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
EPS = 1e-6


def latest_per_game(predictions: Iterable[Prediction]) -> list[Prediction]:
    latest: dict[str, Prediction] = {}
    for p in sorted(predictions, key=lambda p: (parse_utc(p.generated_utc), p.id)):
        latest[p.game_id] = p
    return list(latest.values())


def status_of(p: Prediction, result: GameResult | None) -> str:
    """pending | hit | miss | rescheduled"""
    if result is None:
        return "pending"
    if result.game_date_et != p.date_et:
        return "rescheduled"
    home_won = result.home_score > result.away_score
    return "hit" if (p.final_home_prob >= 0.5) == home_won else "miss"


def score(probs: list[float], outcomes: list[int]) -> dict:
    """probs = home win probability, outcomes = 1 if home won."""
    n = len(probs)
    if n == 0:
        return {"games": 0, "accuracy": None, "brier": None, "log_loss": None}
    hits = sum((p >= 0.5) == bool(y) for p, y in zip(probs, outcomes))
    brier = sum((p - y) ** 2 for p, y in zip(probs, outcomes)) / n
    ll = -sum(math.log(max(EPS, p if y else 1 - p)) for p, y in zip(probs, outcomes)) / n
    return {"games": n, "accuracy": round(hits / n, 4), "brier": round(brier, 4), "log_loss": round(ll, 4)}


def pick_accuracy(picks_home: list[bool], outcomes: list[int]) -> dict:
    """For baselines that name a winner but no probability."""
    n = len(outcomes)
    hits = sum(p == bool(y) for p, y in zip(picks_home, outcomes))
    return {"games": n, "accuracy": round(hits / n, 4) if n else None}


def calibration(probs: list[float], outcomes: list[int]) -> list[dict]:
    """Bins by favourite's probability: how often did the favourite actually win?"""
    bins = []
    for lo, hi in zip(CALIBRATION_EDGES, CALIBRATION_EDGES[1:]):
        rows = []
        for p, y in zip(probs, outcomes):
            conf, won = (p, y) if p >= 0.5 else (1 - p, 1 - y)
            if lo <= conf < hi or (hi == 1.0 and conf == 1.0):
                rows.append((conf, won))
        bins.append({
            "from": lo, "to": hi, "games": len(rows),
            "predicted": round(sum(c for c, _ in rows) / len(rows), 4) if rows else None,
            "actual": round(sum(w for _, w in rows) / len(rows), 4) if rows else None,
        })
    return bins


def accuracy_summary(predictions: list[Prediction], results: dict[str, GameResult]) -> dict:
    latest = latest_per_game(predictions)
    by_status: dict[str, list[Prediction]] = {"pending": [], "hit": [], "miss": [], "rescheduled": []}
    for p in latest:
        by_status[status_of(p, results.get(p.game_id))].append(p)
    graded = by_status["hit"] + by_status["miss"]

    def outcomes(ps: list[Prediction]) -> list[int]:
        return [int(results[p.game_id].home_score > results[p.game_id].away_score) for p in ps]

    def final(ps: list[Prediction]) -> dict:
        return score([p.final_home_prob for p in ps], outcomes(ps))

    ys = outcomes(graded)
    with_net = [p for p in graded if p.net_rating_diff is not None]
    adjusted = [p for p in graded if p.chief_adjustment_pp != 0]
    adj_ys = outcomes(adjusted)
    return {
        "games_predicted": len(latest),
        "games_graded": len(graded),
        "games_pending": len(by_status["pending"]),
        "games_rescheduled": len(by_status["rescheduled"]),
        "small_sample": len(graded) < MIN_MEANINGFUL_GAMES,
        "stages": {
            "model": score([p.model_home_prob for p in graded], ys),
            "chief": score([p.chief_home_prob for p in graded], ys),
            "final": final(graded),
        },
        "baselines": {
            "always_home": pick_accuracy([True] * len(graded), ys),
            "better_net_rating": pick_accuracy([p.net_rating_diff >= 0 for p in with_net], outcomes(with_net)),
            "coin_flip": score([0.5] * len(graded), ys) | {"accuracy": 0.5 if graded else None},
        },
        # Only games where the chief moved the number say anything about the agents' value.
        "agent_effect": {
            "games_adjusted": len(adjusted),
            "moved_toward_result": sum((p.chief_adjustment_pp > 0) == bool(y) for p, y in zip(adjusted, adj_ys)),
            "model_brier": score([p.model_home_prob for p in adjusted], adj_ys)["brier"],
            "chief_brier": score([p.chief_home_prob for p in adjusted], adj_ys)["brier"],
        },
        "by_risk": {
            "normal": final([p for p in graded if not p.filtered]),
            "filtered": final([p for p in graded if p.filtered]),
        },
        "calibration": calibration([p.final_home_prob for p in graded], ys),
    }
