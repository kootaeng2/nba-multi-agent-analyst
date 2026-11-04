"""Stage-2 inputs for today's games: schedule fatigue, team ratings, injury impact.

    python scripts/game_context.py                 # list today's games (US Eastern date)
    python scripts/game_context.py BOS@ORL         # full context for one game
    python scripts/game_context.py BOS@ORL --date 2026-11-01 --json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis.injuries import injury_impact  # noqa: E402
from app.analysis.schedule import rest_advantage, schedule_context  # noqa: E402
from app.analysis.team_ratings import matchup_edges  # noqa: E402
from app.clock import now_et, today_et  # noqa: E402
from app.config import season_for  # noqa: E402
from app.data.game_data import NAME_BY_TRICODE, games_on, load_schedule, load_team_ratings  # noqa: E402
from app.data.injury_report import load_latest_injury_report  # noqa: E402
from app.data.nba_client import NBAClient  # noqa: E402
from app.data.team_data import load_team_depth_inputs  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("matchup", nargs="?", help="AWAY@HOME, e.g. BOS@ORL")
    parser.add_argument("--date", type=date.fromisoformat, default=None, help="US Eastern date (default: today ET)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    day = args.date or today_et()
    season = season_for(day)
    client = NBAClient()
    schedule, schedule_as_of = load_schedule(client, season)
    todays = games_on(schedule, day)

    if not args.matchup:
        print(f"Games on {day} (ET), now {now_et():%Y-%m-%d %H:%M %Z}, schedule as of {schedule_as_of:%H:%M} UTC")
        for g in todays:
            print(f"  {g.away}@{g.home}  {g.tipoff_utc}  status={g.status}  {g.game_id}")
        return 0

    away, home = args.matchup.upper().split("@")
    game = next((g for g in todays if g.home == home and g.away == away), None)
    if game is None:
        print(f"No {away}@{home} game on {day} (ET)")
        return 1

    ratings, ratings_as_of, missing = load_team_ratings(client, season)
    report, report_url = load_latest_injury_report(client, season)
    out: dict = {"game_id": game.game_id, "date_et": str(day), "matchup": f"{away}@{home}",
                 "data_as_of": {"schedule": schedule_as_of.isoformat(), "ratings": ratings_as_of.isoformat(),
                                "injury_report": report.report_time if report else None},
                 "injury_report_url": report_url, "teams": {}}
    for abbr in (home, away):
        players = load_team_depth_inputs(client, abbr, season).players
        out["teams"][abbr] = {
            "schedule": schedule_context(abbr, game, schedule).to_dict(),
            "ratings": ratings[abbr].to_dict(),
            "injuries": injury_impact(NAME_BY_TRICODE[abbr], players, report, f"{away}@{home}").to_dict(),
        }
    h, a = out["teams"][home], out["teams"][away]
    out["edges"] = matchup_edges(ratings[home], ratings[away]) | rest_advantage(
        schedule_context(home, game, schedule), schedule_context(away, game, schedule))
    out["missing"] = missing + client.failures

    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
        return 0

    print(f"{away} @ {home}  {day} ET  game {game.game_id}")
    print(f"injury report: {out['data_as_of']['injury_report']} ET  ({report_url})")
    for abbr, t in ((home, h), (away, a)):
        s, r, i = t["schedule"], t["ratings"], t["injuries"]
        print(f"\n[{abbr}] {'home' if s['is_home'] else 'away'}")
        print(f"  schedule: rest {s['rest_days']}d  b2b={s['back_to_back']}  3in4={s['three_in_four']}  "
              f"last7={s['games_last_7']}  road_trip_game={s['road_trip_game']}  travel {s['travel_km']} km  "
              f"tz {s['tz_shift']}  fatigue {s['fatigue_index']}  {s['notes']}")
        print(f"  ratings:  ORtg {r['off_rating']}  DRtg {r['def_rating']}  Net {r['net_rating']} (#{r['net_rank']})  "
              f"Pace {r['pace']}   raw net {r['raw']['net_rating']} in {r['games']}g, "
              f"prior {r['prior']['net_rating'] if r['prior'] else '-'}")
        print(f"  form:     last {r['form_games']}: {r['form_wins']}-{r['form_losses']}, net {r['form_net_rating']}  "
              f"{r['notes']}")
        print(f"  injuries: rating full {i['team_rating_full']} -> expected {i['team_rating_expected']} "
              f"({i['expected_delta']:+}) / worst {i['team_rating_worst']} ({i['worst_delta']:+})  "
              f"rotation out {i['rotation_out']}, questionable {i['rotation_questionable']}")
        for p in i["listed"]:
            print(f"    {p['status']:12} {p['name']:24} rot={p['in_rotation']!s:5} MPG {p['mpg']:4}  "
                  f"rating {p['rating']:5}  {p['reason']}")
        if i["unmatched"]:
            print(f"    unmatched: {', '.join(i['unmatched'])}")
        for n in i["notes"]:
            print(f"    note: {n}")
    print(f"\nedges (home - away): {out['edges']}")
    for m in out["missing"]:
        print(f"WARNING: {m}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
