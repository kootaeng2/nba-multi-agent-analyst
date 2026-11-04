"""Print a depth report for one team.

    python scripts/depth_report.py BOS
    python scripts/depth_report.py BOS --season 2025-26 --json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis.depth import analyze_depth  # noqa: E402
from app.config import current_season  # noqa: E402
from app.data.nba_client import NBAClient  # noqa: E402
from app.data.team_data import load_team_depth_inputs  # noqa: E402


def _fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.1f}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("team", help="Team abbreviation, e.g. BOS")
    parser.add_argument("--season", default=current_season())
    parser.add_argument("--json", action="store_true", help="Print raw JSON instead of a table")
    parser.add_argument("--no-blend", action="store_true", help="Use this season's PIE only (no prior shrinkage)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    client = NBAClient()
    inputs = load_team_depth_inputs(client, args.team, args.season, blend_prior=not args.no_blend)
    report = analyze_depth(inputs.team_abbr, inputs.season, inputs.players, inputs.bench_net_rating)

    if args.json:
        out = report.to_dict() | {"data_as_of": inputs.data_as_of.isoformat(), "missing": inputs.missing}
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    print(f"{inputs.team_name} ({inputs.season})  data as of {inputs.data_as_of:%Y-%m-%d %H:%M} UTC")
    print(f"depth_score: {report.depth_score}   components: {report.components}")
    print(f"starters avg {report.starters_avg_rating}  bench avg {report.bench_avg_rating}  "
          f"drop_off {report.drop_off}  team rating {report.team_rating}")
    print(f"rotation share: minutes {report.rotation_minutes_share:.1%}  points {report.rotation_points_share:.1%}  "
          f"bench net rating {_fmt(report.bench_net_rating)} (raw {_fmt(inputs.raw_bench_net_rating)})")
    print("\nRotation (PIE x100; rating = blended, raw = this season, prior = last season):")
    for r in report.rotation:
        print(f"  {r.role:7} {r.name:24} {'/'.join(r.positions):5} GP {r.games_played:3}  "
              f"MPG {r.mpg:5.1f}  rating {r.rating:5.1f}  raw {_fmt(r.raw_rating):>5}  "
              f"prior {_fmt(r.prior_rating):>5}  conf {r.confidence:.2f} ({r.confidence_label})")
    print("\nPosition coverage:")
    for c in report.coverage:
        print(f"  {c.position}: starters={c.starters} backups={c.backups}")
    print("\nAbsence simulation (team rating delta):")
    for a in sorted(report.absences, key=lambda a: a.delta):
        print(f"  without {a.name:24} -> {a.replacement_name:24} ({a.replacement_rating:5.1f}) "
              f"delta {a.delta:+.2f}  pos_match={a.positional_match}  conf {a.confidence:.2f}")
    for w in report.warnings + [f"missing: {m}" for m in inputs.missing] + client.failures:
        print(f"WARNING: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
