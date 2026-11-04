"""Agent pipeline: 5 analysts (parallel) -> 2-round debate -> chief analyst -> risk checker.

Numbers flow only from code:
  model.home_win_prob (win_prob.py) --chief adjustment (bounded +-5pp)--> chief_home_prob
  --risk shrink (risk.py)--> final_home_prob
Every agent's text is checked for numbers that aren't in FACTS; offenders get one retry, and
whatever remains is recorded in the report under `grounding`.

`on_event` receives progress events (the WebSocket layer forwards them to the pixel office).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Awaitable, Callable

from app.agents import prompts
from app.agents.grounding import text_of, ungrounded_numbers
from app.agents.llm import LLM
from app.model.risk import apply_shrink, assess_risk

logger = logging.getLogger(__name__)

EventSink = Callable[[dict], Awaitable[None] | None]

EFFORT = {"analyst": "medium", "advocate": "medium", "chief": "high", "risk": "low"}
DEBATE_ROUNDS = 2
PROB_FLOOR, PROB_CEIL = 0.02, 0.98
MAX_ADJUSTMENT_PP = 5


class Pipeline:
    def __init__(self, llm: LLM, on_event: EventSink | None = None):
        self.llm = llm
        self.on_event = on_event
        self.grounding: dict[str, list[str]] = {}

    async def _emit(self, **event) -> None:
        if self.on_event is None:
            return
        event.setdefault("ts", datetime.now(timezone.utc).isoformat(timespec="seconds"))
        result = self.on_event(event)
        if asyncio.iscoroutine(result):
            await result

    async def _agent(self, agent_id: str, system: str, user: str, schema: dict, effort: str,
                     facts: dict, say: Callable[[dict], str]) -> dict:
        await self._emit(type="agent_start", agent=agent_id, name=prompts.AGENT_NAMES[agent_id])
        out = await self.llm.complete_json(system=system, user=user, schema=schema, effort=effort)
        bad = ungrounded_numbers(text_of(out), facts)
        if bad:
            logger.info("%s: ungrounded numbers %s, retrying once", agent_id, bad)
            await self._emit(type="agent_retry", agent=agent_id, ungrounded=bad)
            out = await self.llm.complete_json(system=system, user=prompts.grounding_retry_prompt(user, bad),
                                               schema=schema, effort=effort)
            bad = ungrounded_numbers(text_of(out), facts)
        if bad:
            logger.warning("%s: numbers still not in FACTS after retry: %s", agent_id, bad)
            self.grounding[agent_id] = bad
        await self._emit(type="agent_message", agent=agent_id, name=prompts.AGENT_NAMES[agent_id],
                         text=say(out), output=out)
        return out

    async def run(self, facts: dict) -> dict:
        system = prompts.system_prompt(facts)
        home, away = facts["game"]["home"], facts["game"]["away"]

        # 1) analysts in parallel
        await self._emit(type="phase", phase="analysis")
        keys = list(prompts.ANALYSTS)
        results = await asyncio.gather(*(
            self._agent(k, system, prompts.analyst_prompt(k), prompts.ANALYST_SCHEMA, EFFORT["analyst"],
                        facts, lambda o: o["summary"])
            for k in keys
        ))
        analysts = dict(zip(keys, results))

        # 2) debate: both advocates speak in parallel each round, seeing the other's previous turn
        await self._emit(type="phase", phase="debate")
        debate: list[dict] = []
        last = {"home": None, "away": None}
        for round_no in range(1, DEBATE_ROUNDS + 1):
            h, a = await asyncio.gather(*(
                self._agent(f"{side}_advocate", system,
                            prompts.advocate_prompt(side, analysts, round_no, last["away" if side == "home" else "home"]),
                            prompts.ADVOCATE_SCHEMA, EFFORT["advocate"], facts, lambda o: o["argument"])
                for side in ("home", "away")
            ))
            last = {"home": h, "away": a}
            debate.append({"round": round_no, "home": h, "away": a})

        # 3) chief analyst: winner + bounded adjustment; probability arithmetic stays in code
        await self._emit(type="phase", phase="decision")
        chief = await self._agent("chief", system, prompts.chief_prompt(analysts, debate), prompts.CHIEF_SCHEMA,
                                  EFFORT["chief"], facts, lambda o: o["summary"])
        model_home = facts["model"]["home_win_prob"]
        # Providers enforce schemas differently; never trust the bound, clamp it.
        adjustment = max(-MAX_ADJUSTMENT_PP, min(MAX_ADJUSTMENT_PP, int(chief["adjustment_pp"])))
        chief["adjustment_pp"] = adjustment
        chief_home = min(PROB_CEIL, max(PROB_FLOOR, model_home + adjustment / 100))
        implied = "home" if chief_home >= 0.5 else "away"
        notes = []
        if chief["winner"] != implied:
            notes.append(f"chief picked {chief['winner']} but adjusted probability favours {implied}; "
                         "using the probability")
        if len(chief["key_reasons"]) != 3:
            notes.append(f"chief gave {len(chief['key_reasons'])} key reasons instead of 3")

        # 4) risk checker: code flags decide the shrink, the agent explains it
        await self._emit(type="phase", phase="risk")
        risk = assess_risk(facts)
        flags = [f.__dict__ for f in risk.flags]
        risk_llm = await self._agent("risk", system, prompts.risk_prompt(chief, flags), prompts.RISK_SCHEMA,
                                     EFFORT["risk"], facts, lambda o: o["assessment"])
        final_home = apply_shrink(chief_home, risk.total_shrink)
        winner = home if final_home >= 0.5 else away

        prediction = {
            "winner": winner,
            "winner_side": "home" if winner == home else "away",
            "home_win_prob": final_home,
            "confidence_pct": round(max(final_home, 1 - final_home) * 100, 1),
            "filtered": risk.filtered,
        }
        await self._emit(type="final", prediction=prediction)

        return {
            "game": facts["game"],
            "data_as_of": facts["data_as_of"],
            "prediction": prediction,
            "probability_trail": {
                "model_home_prob": model_home,
                "chief_adjustment_pp": chief["adjustment_pp"],
                "chief_home_prob": round(chief_home, 3),
                "risk_shrink": risk.total_shrink,
                "final_home_prob": final_home,
            },
            "model": facts["model"],
            "analysts": analysts,
            "debate": debate,
            "chief": chief,
            "risk": {"flags": flags, "total_shrink": risk.total_shrink, "filtered": risk.filtered,
                     "assessment": risk_llm},
            "grounding": self.grounding,
            "notes": notes,
            "llm": {"model": getattr(self.llm, "model", "fake"), "usage": self.llm.usage.__dict__},
            "disclaimer": prompts.DISCLAIMER,
            "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
