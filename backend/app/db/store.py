"""Prediction storage (SQLite via SQLAlchemy).

`predictions` keeps every run; `results` keeps one row per finished game. Probabilities are stored
at each stage (code model -> chief -> final) so the agents' contribution can be measured.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import Boolean, Float, Integer, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.config import BACKEND_DIR

DEFAULT_DB_PATH = BACKEND_DIR / "predictions.sqlite3"


class InvalidPredictionError(ValueError):
    """The report must not be stored (e.g. its inputs were gathered after tip-off)."""


class Base(DeclarativeBase):
    pass


class Prediction(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    game_id: Mapped[str] = mapped_column(String(16), index=True)
    date_et: Mapped[str] = mapped_column(String(10), index=True)
    home: Mapped[str] = mapped_column(String(3))
    away: Mapped[str] = mapped_column(String(3))
    tipoff_utc: Mapped[str] = mapped_column(String(32))
    generated_utc: Mapped[str] = mapped_column(String(32))
    model_home_prob: Mapped[float] = mapped_column(Float)
    chief_adjustment_pp: Mapped[int] = mapped_column(Integer)
    chief_home_prob: Mapped[float] = mapped_column(Float)
    risk_shrink: Mapped[float] = mapped_column(Float)
    final_home_prob: Mapped[float] = mapped_column(Float)
    net_rating_diff: Mapped[float | None] = mapped_column(Float, nullable=True)  # baseline: home minus away
    filtered: Mapped[bool] = mapped_column(Boolean)
    llm_model: Mapped[str] = mapped_column(String(64))
    report_json: Mapped[str] = mapped_column(Text)

    @property
    def report(self) -> dict:
        return json.loads(self.report_json)


class GameResult(Base):
    __tablename__ = "results"

    game_id: Mapped[str] = mapped_column(String(16), primary_key=True)
    game_date_et: Mapped[str] = mapped_column(String(10))
    home_score: Mapped[int] = mapped_column(Integer)
    away_score: Mapped[int] = mapped_column(Integer)
    recorded_utc: Mapped[str] = mapped_column(String(32))


def parse_utc(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Store:
    def __init__(self, path: Path | str | None = None):
        path = path or os.getenv("PREDICTIONS_DB") or DEFAULT_DB_PATH
        self.engine = create_engine(f"sqlite:///{path}")
        Base.metadata.create_all(self.engine)
        self._session = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Session:
        return self._session()

    def save_report(self, report: dict) -> int:
        """Store a pipeline report. Saving the same report twice returns the existing id.

        Both the inputs and the finished report must predate tip-off: anything later could have
        seen the game, and would inflate accuracy.
        """
        game, trail = report["game"], report["probability_trail"]
        if not game.get("tipoff_utc"):
            raise InvalidPredictionError(f"{game['matchup']}: no tip-off time, cannot prove this predates the game")
        tipoff = parse_utc(game["tipoff_utc"])
        if max(parse_utc(report["data_as_of"]["built_utc"]), parse_utc(report["generated_utc"])) >= tipoff:
            raise InvalidPredictionError(f"{game['matchup']} {game['date_et']}: report finished after tip-off")

        with self.session() as s:
            existing = s.scalar(select(Prediction.id).where(
                Prediction.game_id == game["game_id"], Prediction.generated_utc == report["generated_utc"]))
            if existing is not None:
                return existing
            row = Prediction(
                game_id=game["game_id"], date_et=game["date_et"], home=game["home"], away=game["away"],
                tipoff_utc=game["tipoff_utc"], generated_utc=report["generated_utc"],
                model_home_prob=trail["model_home_prob"], chief_adjustment_pp=trail["chief_adjustment_pp"],
                chief_home_prob=trail["chief_home_prob"], risk_shrink=trail["risk_shrink"],
                final_home_prob=trail["final_home_prob"],
                net_rating_diff=report.get("facts", {}).get("edges_home_minus_away", {}).get("net_rating_diff"),
                filtered=report["prediction"]["filtered"], llm_model=report["llm"]["model"],
                report_json=json.dumps(report, ensure_ascii=False),
            )
            s.add(row)
            s.commit()
            return row.id

    def get(self, prediction_id: int) -> Prediction | None:
        with self.session() as s:
            return s.get(Prediction, prediction_id)

    def predictions(self, limit: int | None = None) -> list[Prediction]:
        """Newest first."""
        with self.session() as s:
            return list(s.scalars(select(Prediction).order_by(Prediction.generated_utc.desc(),
                                                              Prediction.id.desc()).limit(limit)))

    def set_report(self, prediction_id: int, report: dict) -> None:
        """Replace a stored report's JSON. Only for display-only additions; scored columns are untouched."""
        with self.session() as s:
            s.get(Prediction, prediction_id).report_json = json.dumps(report, ensure_ascii=False)
            s.commit()

    def results(self) -> dict[str, GameResult]:
        with self.session() as s:
            return {r.game_id: r for r in s.scalars(select(GameResult))}

    def save_result(self, game_id: str, game_date_et: str, home_score: int, away_score: int) -> None:
        with self.session() as s:
            s.merge(GameResult(game_id=game_id, game_date_et=game_date_et, home_score=home_score,
                               away_score=away_score,
                               recorded_utc=datetime.now(timezone.utc).isoformat(timespec="seconds")))
            s.commit()

    def count_generated_on(self, utc_day: str) -> int:
        with self.session() as s:
            return s.scalar(select(func.count()).where(Prediction.generated_utc.startswith(utc_day))) or 0
