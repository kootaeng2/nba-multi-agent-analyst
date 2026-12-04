"""HTTP + WebSocket API.

    uvicorn app.api.main:app --reload        # from backend/, http://127.0.0.1:8000/docs

No authentication: run it locally, or put it behind something before exposing it.
"""

from __future__ import annotations

import asyncio
import os
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Callable

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.agents.facts import GameFacts, build_game_facts
from app.agents import prompts
from app.agents.grounding import ungrounded_numbers
from app.agents.llm import LLM, LLMError, make_llm
from app.agents.prompts import DISCLAIMER
from app.analysis.depth import analyze_depth
from app.clock import today_et
from app.config import current_season, season_for
from app.data.game_data import games_on, load_schedule
from app.data.nba_client import DataUnavailableError, NBAClient
from app.data.team_data import load_team_depth_inputs
from app.db.store import GameResult, Prediction, Store
from app.services.accuracy import accuracy_summary, latest_per_game, status_of
from app.services.jobs import JobManager
from app.services.predict import run_prediction, unpredictable_reason
from app.services.results import update_results

ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]  # Vite dev server


def max_predictions_per_day() -> int:
    return int(os.getenv("MAX_PREDICTIONS_PER_DAY", "10"))


@dataclass
class Services:
    """Everything the routes need; tests swap in fakes."""
    store: Store
    client: NBAClient
    llm_factory: Callable[[], LLM] = make_llm
    facts_builder: Callable[[NBAClient, str, str, date], GameFacts] = build_game_facts
    jobs: JobManager = field(default_factory=JobManager)
    nba_lock: threading.Lock = field(default_factory=threading.Lock)  # NBAClient throttles; not thread-safe
    asks: dict[int, int] = field(default_factory=dict)  # questions per prediction; resets on restart

    async def nba(self, fn, *args):
        def locked():
            with self.nba_lock:
                return fn(*args)
        return await asyncio.to_thread(locked)


class PredictRequest(BaseModel):
    date: date
    home: str = Field(pattern="^[A-Z]{3}$")
    away: str = Field(pattern="^[A-Z]{3}$")


class AskRequest(BaseModel):
    question: str = Field(min_length=2, max_length=300)


MAX_ASKS_PER_PREDICTION = 5


def prediction_row(p: Prediction, result: GameResult | None, counted: bool) -> dict:
    return {
        "id": p.id, "game_id": p.game_id, "date_et": p.date_et, "home": p.home, "away": p.away,
        "tipoff_utc": p.tipoff_utc, "generated_utc": p.generated_utc,
        "winner": p.home if p.final_home_prob >= 0.5 else p.away,
        "model_home_prob": p.model_home_prob, "chief_adjustment_pp": p.chief_adjustment_pp,
        "chief_home_prob": p.chief_home_prob, "risk_shrink": p.risk_shrink,
        "final_home_prob": p.final_home_prob, "filtered": p.filtered, "llm_model": p.llm_model,
        "status": status_of(p, result),
        "counted": counted,   # False: a later prediction of the same game is graded instead
        "home_score": result.home_score if result else None,
        "away_score": result.away_score if result else None,
    }


def create_app(services_factory: Callable[[], Services] | None = None) -> FastAPI:
    factory = services_factory or (lambda: Services(store=Store(), client=NBAClient()))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.services = factory()
        yield
        await app.state.services.jobs.shutdown()

    app = FastAPI(title="NBA analyst office", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=ALLOWED_ORIGINS, allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type"])

    def svc() -> Services:
        return app.state.services

    @app.exception_handler(DataUnavailableError)
    async def data_unavailable(_: Request, exc: DataUnavailableError):
        return JSONResponse({"detail": f"data source unavailable: {exc}"}, status_code=503)

    @app.get("/api/health")
    async def health():
        return {"ok": True, "disclaimer": DISCLAIMER}

    @app.get("/api/games")
    async def games(day: date | None = None):
        day = day or today_et()
        schedule, as_of = await svc().nba(load_schedule, svc().client, season_for(day))
        rows = []
        for g in games_on(schedule, day):
            reason = unpredictable_reason(g)
            rows.append({"game_id": g.game_id, "home": g.home, "away": g.away, "tipoff_utc": g.tipoff_utc,
                         "status": g.status, "home_score": g.home_score, "away_score": g.away_score,
                         "predictable": reason is None, "reason": reason})
        return {"date_et": str(day), "data_as_of_utc": as_of.isoformat(timespec="seconds"),
                "games": rows, "disclaimer": DISCLAIMER}

    @app.get("/api/depth/{team}")
    async def depth(team: str):
        season = current_season()
        try:
            inputs = await svc().nba(load_team_depth_inputs, svc().client, team.upper(), season)
        except ValueError as exc:
            raise HTTPException(404, str(exc))
        report = analyze_depth(inputs.team_abbr, season, inputs.players, inputs.bench_net_rating)
        return report.to_dict() | {"team_name": inputs.team_name, "missing": inputs.missing,
                                   "data_as_of_utc": inputs.data_as_of.isoformat(timespec="seconds")}

    @app.post("/api/predictions", status_code=202)
    async def start_prediction(req: PredictRequest):
        s = svc()
        key = f"{req.date} {req.away}@{req.home}"
        if job := s.jobs.find_active(key):
            return job.to_dict()
        schedule, _ = await s.nba(load_schedule, s.client, season_for(req.date))
        game = next((g for g in games_on(schedule, req.date) if (g.home, g.away) == (req.home, req.away)), None)
        if game is None:
            raise HTTPException(404, f"no {req.away}@{req.home} game on {req.date} (ET)")
        if reason := unpredictable_reason(game):
            raise HTTPException(409, reason)
        # Again: another request may have submitted it while we waited for the schedule.
        if job := s.jobs.find_active(key):
            return job.to_dict()
        today = str(datetime.now(timezone.utc).date())
        used = s.store.count_generated_on(today) + s.jobs.unstored_on(today)
        if used >= max_predictions_per_day():
            raise HTTPException(429, f"daily limit of {max_predictions_per_day()} predictions reached")

        def build():
            if late := unpredictable_reason(game):  # it may have waited in the queue
                raise ValueError(late)
            with s.nba_lock:
                return s.facts_builder(s.client, req.home, req.away, req.date)

        return s.jobs.submit(key, lambda emit: run_prediction(build, s.llm_factory, s.store, emit)).to_dict()

    @app.get("/api/jobs/{job_id}")
    async def job_status(job_id: str):
        job = svc().jobs.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "unknown job")
        return job.to_dict()

    @app.websocket("/ws/jobs/{job_id}")
    async def job_events(ws: WebSocket, job_id: str):
        # CORS doesn't cover WebSockets; non-browser clients send no Origin.
        origin = ws.headers.get("origin")
        if origin and origin not in ALLOWED_ORIGINS:
            await ws.close(code=1008)
            return
        job = svc().jobs.jobs.get(job_id)
        await ws.accept()
        if job is None:
            await ws.send_json({"type": "error", "message": "unknown job"})
            await ws.close(code=4404)
            return
        try:
            async for event in job.stream():
                await ws.send_json(event)
            await ws.close()
        except WebSocketDisconnect:
            pass

    @app.get("/api/predictions")
    async def predictions(limit: int = Query(50, ge=1, le=500)):
        everything = svc().store.predictions()
        results = svc().store.results()
        counted = {p.id for p in latest_per_game(everything)}
        return {"predictions": [prediction_row(p, results.get(p.game_id), p.id in counted)
                                for p in everything[:limit]], "disclaimer": DISCLAIMER}

    @app.get("/api/predictions/{prediction_id}")
    async def prediction(prediction_id: int):
        p = svc().store.get(prediction_id)
        if p is None:
            raise HTTPException(404, "unknown prediction")
        counted = {x.id for x in latest_per_game(svc().store.predictions())}
        return prediction_row(p, svc().store.results().get(p.game_id), p.id in counted) | {"report": p.report}

    @app.post("/api/predictions/{prediction_id}/ask")
    async def ask(prediction_id: int, req: AskRequest):
        s = svc()
        p = s.store.get(prediction_id)
        if p is None:
            raise HTTPException(404, "unknown prediction")
        if s.asks.get(prediction_id, 0) >= MAX_ASKS_PER_PREDICTION:
            raise HTTPException(429, f"예측 하나당 질문은 {MAX_ASKS_PER_PREDICTION}회까지입니다")
        facts = p.report.get("facts")
        if not facts:
            raise HTTPException(409, "이 예측에는 분석 자료(FACTS)가 저장되어 있지 않아 질문할 수 없습니다")
        s.asks[prediction_id] = s.asks.get(prediction_id, 0) + 1
        user = prompts.ask_prompt(req.question, p.report)
        try:
            llm = s.llm_factory()  # a missing key raises LLMError
            out = await llm.complete_json(system=prompts.system_prompt(facts), user=user,
                                          schema=prompts.ASK_SCHEMA, effort="low")
            # Numbers may come from FACTS or the stored report (probabilities live there).
            known = {"facts": facts, "report": {k: v for k, v in p.report.items() if k != "facts"}}
            if bad := ungrounded_numbers(out["answer"], known):
                out = await llm.complete_json(system=prompts.system_prompt(facts),
                                              user=prompts.grounding_retry_prompt(user, bad),
                                              schema=prompts.ASK_SCHEMA, effort="low")
                bad = ungrounded_numbers(out["answer"], known)
        except LLMError as exc:
            s.asks[prediction_id] -= 1  # a failed call should not use up a question
            raise HTTPException(502, str(exc))
        return {"answer": out["answer"], "ungrounded": bad, "asks_left": MAX_ASKS_PER_PREDICTION - s.asks[prediction_id]}

    @app.post("/api/results/update")
    async def refresh_results():
        return await svc().nba(update_results, svc().store, svc().client)

    @app.get("/api/accuracy")
    async def accuracy():
        return accuracy_summary(svc().store.predictions(), svc().store.results()) | {"disclaimer": DISCLAIMER}

    return app


app = create_app()
