"""총점 기능 이전에 저장된 예측에 예상 총점·스코어를 채운다 (저장된 FACTS의 레이팅으로 계산, 표시용 값만 추가).

    python scripts/backfill_total.py
"""

from __future__ import annotations

import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.store import DEFAULT_DB_PATH, Store  # noqa: E402
from app.model.win_prob import expected_score  # noqa: E402


def main() -> int:
    shutil.copy2(DEFAULT_DB_PATH, DEFAULT_DB_PATH.with_name(f"predictions_backup_{datetime.now():%Y%m%d_%H%M%S}.sqlite3"))
    store = Store()
    for p in store.predictions():
        report = p.report
        model = report["model"]
        if model.get("expected_total") is not None:
            continue
        t = report["facts"]["teams"]
        h, a = t[p.home]["ratings"], t[p.away]["ratings"]
        total, hp, ap = expected_score(h["off_rating"], h["def_rating"], a["off_rating"], a["def_rating"],
                                       (h["pace"] + a["pace"]) / 2, model["expected_margin"])
        model.update(expected_total=total, expected_home_pts=hp, expected_away_pts=ap)
        store.set_report(p.id, report)
        print(f"{p.id} {p.away}@{p.home}: {ap} - {hp} (총 {total})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
