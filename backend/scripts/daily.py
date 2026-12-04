"""하루 한 번 실행: DB 백업 -> 결과 갱신 -> 오늘(ET) 아직 예측하지 않은 경기 전부 예측.

    python scripts/daily.py              # 오늘 경기
    python scripts/daily.py --date 2026-12-05
    python scripts/daily.py --no-predict # 백업과 결과 갱신만
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import shutil
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agents.facts import build_game_facts  # noqa: E402
from app.agents.llm import make_llm  # noqa: E402
from app.clock import today_et  # noqa: E402
from app.data.game_data import games_on, load_schedule  # noqa: E402
from app.data.nba_client import NBAClient  # noqa: E402
from app.db.store import DEFAULT_DB_PATH, Store  # noqa: E402
from app.config import season_for  # noqa: E402
from app.services.predict import run_prediction, unpredictable_reason  # noqa: E402
from app.services.results import update_results  # noqa: E402

BACKUP_DIR = DEFAULT_DB_PATH.parent / "backups"
KEEP_BACKUPS = 14


def backup() -> None:
    if not DEFAULT_DB_PATH.exists():
        return
    BACKUP_DIR.mkdir(exist_ok=True)
    shutil.copy2(DEFAULT_DB_PATH, BACKUP_DIR / f"predictions_{datetime.now():%Y%m%d_%H%M%S}.sqlite3")
    for old in sorted(BACKUP_DIR.glob("predictions_*.sqlite3"))[:-KEEP_BACKUPS]:
        old.unlink()


async def quiet(_event: dict) -> None:
    pass


async def main_async(args) -> int:
    day = args.date or today_et()
    backup()
    client, store = NBAClient(), Store()
    print("results:", update_results(store, client))
    if args.no_predict:
        return 0

    schedule, _ = load_schedule(client, season_for(day))
    done = {p.game_id for p in store.predictions()}
    failed = 0
    for g in games_on(schedule, day):
        name = f"{g.away}@{g.home}"
        if g.game_id in done:
            print(f"{name}: already predicted")
        elif reason := unpredictable_reason(g):
            print(f"{name}: skipped ({reason})")
        else:
            try:  # one failing game (e.g. rate limit) must not stop the rest
                pid = await run_prediction(lambda g=g: build_game_facts(client, g.home, g.away, day),
                                           make_llm, store, quiet)
                print(f"{name}: stored id {pid}")
            except Exception as exc:
                failed += 1
                print(f"{name}: FAILED ({exc})")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    parser.add_argument("--no-predict", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
