"""Deterministic risk flags and confidence shrinkage (the risk checker's numbers).

Each flag carries a shrink s in [0, 1]. Total shrink S = min(MAX_SHRINK, sum(s)), and

    final_home_prob = 0.5 + (chief_home_prob - 0.5) * (1 - S)

i.e. uncertainty pulls the prediction toward a coin flip. Games with S >= FILTER_THRESHOLD are
marked `filtered`: still predicted and stored, but reported separately in accuracy stats.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

EARLY_SEASON_GAMES = 10
SHRINK = {
    "early_season": 0.15,            # fewer than EARLY_SEASON_GAMES played by either team
    "questionable_rotation": 0.08,   # per rotation player listed Questionable
    "report_not_submitted": 0.15,    # per team whose injury report isn't in yet
    "no_injury_report": 0.25,
    "missing_data": 0.10,            # per missing data source
    "low_sample_rotation": 0.05,     # per team with >= 3 low-confidence rotation players
}
MAX_SHRINK = 0.6
FILTER_THRESHOLD = 0.4


@dataclass
class RiskFlag:
    code: str
    detail: str
    shrink: float


@dataclass
class RiskAssessment:
    flags: list[RiskFlag]
    total_shrink: float
    filtered: bool

    def to_dict(self) -> dict:
        return asdict(self)


def assess_risk(facts: dict) -> RiskAssessment:
    flags: list[RiskFlag] = []
    teams = facts["teams"]

    games = {abbr: t["ratings"]["games"] for abbr, t in teams.items()}
    if min(games.values()) < EARLY_SEASON_GAMES:
        flags.append(RiskFlag("early_season", f"games played {games}", SHRINK["early_season"]))

    if facts["data_as_of"]["injury_report_et"] is None:
        flags.append(RiskFlag("no_injury_report", "no injury report available", SHRINK["no_injury_report"]))

    for abbr, t in teams.items():
        inj = t["injuries"]
        if facts["data_as_of"]["injury_report_et"] is not None and not inj["team_submitted_report"]:
            flags.append(RiskFlag("report_not_submitted", f"{abbr} injury report not submitted yet",
                                  SHRINK["report_not_submitted"]))
        for p in inj["listed"]:
            if p["status"] == "Questionable" and p["in_rotation"]:
                flags.append(RiskFlag("questionable_rotation", f"{abbr} {p['player']} questionable",
                                      SHRINK["questionable_rotation"]))
        low = [r["name"] for r in t["depth"]["rotation"] if r["confidence"] == "low"]
        if len(low) >= 3:
            flags.append(RiskFlag("low_sample_rotation", f"{abbr} low-sample rotation: {', '.join(low)}",
                                  SHRINK["low_sample_rotation"]))

    for m in facts.get("missing_data", []):
        flags.append(RiskFlag("missing_data", m, SHRINK["missing_data"]))

    total = round(min(MAX_SHRINK, sum(f.shrink for f in flags)), 3)
    return RiskAssessment(flags=flags, total_shrink=total, filtered=total >= FILTER_THRESHOLD)


def apply_shrink(home_prob: float, total_shrink: float) -> float:
    return round(0.5 + (home_prob - 0.5) * (1 - total_shrink), 3)
