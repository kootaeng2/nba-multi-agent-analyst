"""Run the full agent pipeline for one game and write the report JSON.

    python scripts/predict.py BOS@ORL                       # today's game (US Eastern date)
    python scripts/predict.py BOS@ORL --date 2026-11-01
    python scripts/predict.py BOS@ORL --facts-only          # build FACTS + model, no LLM calls
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.facts import build_game_facts  # noqa: E402
from app.agents.llm import LLMError, make_llm  # noqa: E402
from app.agents.pipeline import Pipeline  # noqa: E402
from app.clock import today_et  # noqa: E402
from app.config import BACKEND_DIR  # noqa: E402
from app.data.nba_client import NBAClient  # noqa: E402
from app.db.store import InvalidPredictionError, Store  # noqa: E402

REPORTS_DIR = BACKEND_DIR / "reports"


def print_event(event: dict) -> None:
    kind = event["type"]
    if kind == "phase":
        print(f"\n== {event['phase']} ==")
    elif kind == "agent_start":
        print(f"  [{event['name']}] ...")
    elif kind == "agent_retry":
        print(f"  [{event['agent']}] numbers not in FACTS {event['ungrounded']} -> retry")
    elif kind == "agent_message":
        print(f"  [{event['name']}] {event['text']}")
    elif kind == "final":
        print(f"\nFINAL: {event['prediction']}")


async def main_async(args) -> int:
    away, home = args.matchup.upper().split("@")
    day = args.date or today_et()
    gf = build_game_facts(NBAClient(), home, away, day)
    REPORTS_DIR.mkdir(exist_ok=True)
    stem = f"{day}_{away}@{home}"

    if args.facts_only:
        path = REPORTS_DIR / f"{stem}_facts.json"
        path.write_text(json.dumps(gf.facts, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"model: {gf.facts['model']}\nwrote {path}")
        return 0

    try:
        report = await Pipeline(make_llm(), on_event=print_event).run(gf.facts)
    except LLMError as exc:
        print(f"LLM error: {exc}")
        return 2
    report["facts"] = gf.facts
    path = REPORTS_DIR / f"{stem}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        print(f"\nstored prediction id {Store().save_report(report)}")
    except InvalidPredictionError as exc:
        print(f"\nNOT stored for accuracy tracking: {exc}")
    print(f"probability trail: {report['probability_trail']}")
    print(f"grounding issues: {report['grounding'] or 'none'}   notes: {report['notes'] or 'none'}")
    print(f"usage: {report['llm']['usage']}\nwrote {path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matchup", help="AWAY@HOME, e.g. BOS@ORL")
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    parser.add_argument("--facts-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
