"""Run one stored prediction: freshness checks -> facts -> agents -> database."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from typing import Callable

from app.agents.facts import GameFacts
from app.agents.llm import LLM
from app.agents.pipeline import Pipeline
from app.analysis.schedule import ScheduledGame
from app.clock import today_et
from app.db.store import Store, parse_utc
from app.services.jobs import Emit

# Further out, injury reports don't exist and ratings will have moved by tip-off.
MAX_DAYS_AHEAD = 1


def unpredictable_reason(game: ScheduledGame, now: datetime | None = None, today: date | None = None) -> str | None:
    """Why a game can't be predicted now, or None if it can. Cached `status` lags, so tip-off decides too."""
    now = now or datetime.now(timezone.utc)
    if game.status == 3:
        return "game is already final"
    if game.status == 2:
        return "game has started"
    if not game.tipoff_utc:
        return "tip-off time is not set"
    if parse_utc(game.tipoff_utc) <= now:
        return "game has started"
    if game.game_date > (today or today_et()) + timedelta(days=MAX_DAYS_AHEAD):
        return f"more than {MAX_DAYS_AHEAD} day(s) away"
    return None


async def run_prediction(build_facts: Callable[[], GameFacts], make_llm: Callable[[], LLM],
                         store: Store, emit: Emit) -> int:
    llm = make_llm()  # fail on a missing key before spending time on data
    await emit({"type": "phase", "phase": "data"})
    gf = await asyncio.to_thread(build_facts)
    report = await Pipeline(llm, on_event=emit).run(gf.facts)
    report["facts"] = gf.facts
    report["depth"] = {team: d.to_dict() for team, d in gf.depth.items()}
    return await asyncio.to_thread(store.save_report, report)
