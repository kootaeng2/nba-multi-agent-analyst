"""Prediction tracking from the command line.

    python scripts/track.py import reports/2026-11-04_MIL@BOS.json   # store an existing report
    python scripts/track.py update                                   # fetch final scores
    python scripts/track.py accuracy
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.data.nba_client import NBAClient  # noqa: E402
from app.db.store import InvalidPredictionError, Store  # noqa: E402
from app.services.accuracy import accuracy_summary  # noqa: E402
from app.services.results import update_results  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("import").add_argument("report", type=Path, nargs="+")
    sub.add_parser("update")
    sub.add_parser("accuracy")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    store = Store()
    if args.command == "import":
        for path in args.report:
            try:
                print(f"{path.name}: id {store.save_report(json.loads(path.read_text(encoding='utf-8')))}")
            except InvalidPredictionError as exc:
                print(f"{path.name}: rejected ({exc})")
                return 1
    elif args.command == "update":
        out = update_results(store, NBAClient())
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1 if out["errors"] else 0
    else:
        print(json.dumps(accuracy_summary(store.predictions(), store.results()), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
