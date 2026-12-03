from datetime import date, datetime, timezone

import pandas as pd
import pytest

from app.analysis.schedule import ScheduledGame
from app.data.nba_client import DataUnavailableError, FetchResult
from app.db.store import InvalidPredictionError, Store
from app.services.accuracy import accuracy_summary, calibration, score
from app.services.predict import unpredictable_reason
from app.services.results import update_results


def report(game_id="g1", day="2026-11-04", generated="2026-11-04T15:05:00+00:00", built=None,
           model=0.7, adj=0, final=0.6, net=3.0, filtered=False, tipoff="2026-11-05T00:30:00Z"):
    return {
        "game": {"game_id": game_id, "date_et": day, "home": "BOS", "away": "MIL", "matchup": "MIL@BOS",
                 "tipoff_utc": tipoff},
        "data_as_of": {"built_utc": built or "2026-11-04T15:00+00:00"},
        "generated_utc": generated,
        "probability_trail": {"model_home_prob": model, "chief_adjustment_pp": adj,
                              "chief_home_prob": model + adj / 100, "risk_shrink": 0.1, "final_home_prob": final},
        "prediction": {"filtered": filtered},
        "llm": {"model": "fake"},
        "facts": {"edges_home_minus_away": {"net_rating_diff": net}},
    }


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.sqlite3")


def summary(store):
    return accuracy_summary(store.predictions(), store.results())


# ---- store

def test_save_is_idempotent_and_survives_reopen(store, tmp_path):
    first = store.save_report(report())
    assert store.save_report(report()) == first
    assert Store(tmp_path / "t.sqlite3").get(first).report["game"]["matchup"] == "MIL@BOS"


@pytest.mark.parametrize("bad", [
    report(generated="2026-11-05T00:30:00+00:00"),
    report(built="2026-11-05T01:00+00:00"),
    report(tipoff=None),
])
def test_post_tipoff_or_unprovable_reports_are_rejected(store, bad):
    with pytest.raises(InvalidPredictionError):
        store.save_report(bad)
    assert store.predictions() == []


# ---- scoring

def test_score_hand_checked():
    s = score([0.8, 0.4], [1, 1])
    assert s == {"games": 2, "accuracy": 0.5, "brier": 0.2, "log_loss": 0.5697}
    assert score([], [])["accuracy"] is None


def test_calibration_uses_favourite_side():
    bins = {b["from"]: b for b in calibration([0.65, 0.35, 1.0], [1, 1, 1])}
    assert bins[0.6] == {"from": 0.6, "to": 0.7, "games": 2, "predicted": 0.65, "actual": 0.5}
    assert bins[0.9]["games"] == 1


def test_stages_are_scored_separately(store):
    store.save_report(report("g1", model=0.7, adj=-5, final=0.55))
    store.save_result("g1", "2026-11-04", 100, 110)  # home lost
    s = summary(store)
    assert s["stages"]["model"]["brier"] == pytest.approx(0.49)
    assert s["stages"]["chief"]["brier"] == pytest.approx(0.4225)
    assert s["stages"]["final"]["brier"] == pytest.approx(0.3025)
    assert s["agent_effect"]["games_adjusted"] == 1 and s["agent_effect"]["moved_toward_result"] == 1
    assert s["baselines"]["always_home"]["accuracy"] == 0.0
    assert s["small_sample"]


def test_only_last_prediction_per_game_counts(store):
    store.save_report(report("g1", final=0.4, generated="2026-11-04T20:00:00+00:00"))
    store.save_report(report("g1", final=0.6, generated="2026-11-04T15:00:00+00:00"))
    store.save_result("g1", "2026-11-04", 110, 100)
    s = summary(store)
    assert s["games_graded"] == 1 and s["stages"]["final"]["accuracy"] == 0.0


def test_pending_and_rescheduled_games_are_not_graded(store):
    store.save_report(report("g1"))
    store.save_report(report("g2"))
    store.save_result("g2", "2026-12-20", 100, 90)
    s = summary(store)
    assert (s["games_graded"], s["games_pending"], s["games_rescheduled"]) == (0, 1, 1)


def test_filtered_games_reported_separately(store):
    store.save_report(report("g1", filtered=True))
    store.save_result("g1", "2026-11-04", 110, 100)
    s = summary(store)
    assert s["by_risk"]["filtered"]["games"] == 1 and s["by_risk"]["normal"]["games"] == 0


# ---- results

def frame(status=3, home=110, away=100, day="11/04/2026 00:00:00", game_id="g1", home_team="BOS"):
    return pd.DataFrame([{"gameId": game_id, "gameDate": day, "homeTeam_teamTricode": home_team,
                          "awayTeam_teamTricode": "MIL", "arenaCity": "Boston", "isNeutral": False,
                          "gameStatus": status, "homeTeam_score": home, "awayTeam_score": away,
                          "gameDateTimeUTC": "2026-11-05T00:30:00Z"}])


class FakeClient:
    def __init__(self, df=None, stale=False, error=None):
        self.df, self.stale, self.error, self.calls = df, stale, error, []

    def schedule(self, season, max_age_seconds=None):
        self.calls.append((season, max_age_seconds))
        if self.error:
            raise self.error
        return FetchResult([self.df], datetime.now(timezone.utc), False, self.stale)


TODAY = date(2026, 11, 5)


def test_update_records_final_score_once(store):
    store.save_report(report())
    client = FakeClient(frame())
    assert update_results(store, client, TODAY)["updated"] == ["2026-11-04 MIL@BOS 100-110"]
    assert client.calls == [("2026-27", 600)]
    assert update_results(store, client, TODAY)["updated"] == [] and len(client.calls) == 1


@pytest.mark.parametrize("client", [
    FakeClient(frame(status=2, home=80, away=70)),
    FakeClient(frame(), stale=True),
    FakeClient(error=DataUnavailableError("down")),
    FakeClient(frame(game_id="other")),
    FakeClient(frame(home_team="LAL")),
    FakeClient(frame(home=0, away=0)),
])
def test_update_never_guesses(store, client):
    store.save_report(report())
    out = update_results(store, client, TODAY)
    assert store.results() == {} and (out["errors"] or out["not_final"])


# ---- predictability

NOW = datetime(2026, 11, 4, 15, tzinfo=timezone.utc)


def game(status=1, tipoff="2026-11-05T00:30:00Z", day=date(2026, 11, 4)):
    return ScheduledGame("g1", day, "BOS", "MIL", status=status, tipoff_utc=tipoff)


def test_predictable_before_tipoff():
    assert unpredictable_reason(game(), NOW, date(2026, 11, 4)) is None


@pytest.mark.parametrize("g", [
    game(status=3), game(status=2), game(tipoff=None),
    game(tipoff="2026-11-04T14:59:00Z"),   # cached status still says scheduled
    game(tipoff="2026-11-07T00:30:00Z", day=date(2026, 11, 6)),
])
def test_unpredictable(g):
    assert unpredictable_reason(g, NOW, date(2026, 11, 4))
