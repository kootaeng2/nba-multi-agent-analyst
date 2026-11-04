"""Official NBA injury report: parsing and impact. Pure functions only (no PDF / network I/O).

Parsing works on positioned words (as produced by pdfplumber.extract_words) rather than raw text,
because the PDF drops spaces in extracted text and wraps long reasons above *and* below a row.
Each row is anchored by a word in the status column; date/time/matchup/team cells only appear on
the first row of their group and are carried forward (also across pages).

Impact: rotation players listed Out/Doubtful are removed together (the "expected" lineup);
Questionable players are additionally removed for a "worst case". Each removed player is
replaced via the depth module's replacement logic, never reusing a replacement.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field

from app.analysis.depth import (
    POSITION_MISMATCH_PENALTY,
    REPLACEMENT_LEVEL_RATING,
    PlayerSeason,
    minutes_weighted_rating,
    pick_replacement,
    select_rotation,
)

# Column left edges in PDF points (landscape letter), from the report header.
COLUMNS = {
    "game_date": 20.0,
    "game_time": 115.0,
    "matchup": 195.0,
    "team": 260.0,
    "player": 420.0,
    "status": 580.0,
    "reason": 660.0,
}
STATUSES = {"Out", "Doubtful", "Questionable", "Probable", "Available"}
EXPECTED_OUT = {"Out", "Doubtful"}
UNCERTAIN = {"Questionable"}
LINE_TOLERANCE = 3.0  # words within this many points vertically are on the same line
NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv"}
# Report team names that differ from nba_api's full names.
TEAM_ALIASES = {"LA Clippers": "Los Angeles Clippers"}


@dataclass
class InjuryEntry:
    game_date: str
    game_time: str
    matchup: str            # "BOS@ORL"
    team: str               # full name as printed, e.g. "Boston Celtics"
    player: str             # "First Last"
    status: str
    reason: str


@dataclass
class InjuryReport:
    report_time: str                    # as printed in the header, US Eastern
    entries: list[InjuryEntry]
    not_submitted: list[tuple[str, str]]  # (matchup, team) pairs marked "NOT YET SUBMITTED"


@dataclass
class PlayerAbsence:
    player_id: int
    name: str
    status: str
    reason: str
    in_rotation: bool
    mpg: float
    rating: float


@dataclass
class InjuryImpact:
    team: str
    report_time: str | None
    submitted: bool
    listed: list[PlayerAbsence]
    unmatched: list[str]                # listed players with no games this season (see note)
    team_rating_full: float             # rotation at full strength
    team_rating_expected: float         # Out + Doubtful removed
    team_rating_worst: float            # + Questionable removed
    expected_delta: float
    worst_delta: float
    rotation_out: int
    rotation_questionable: int
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ---- parsing ------------------------------------------------------------

def _column(x0: float) -> str:
    col = "game_date"
    for name, left in COLUMNS.items():
        if x0 >= left:
            col = name
    return col


def _group_lines(words: list[dict]) -> list[tuple[float, dict[str, str]]]:
    """Group words into visual lines, then into column cells. Returns [(top, {col: text})]."""
    lines: list[tuple[float, list[dict]]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0] - w["top"]) <= LINE_TOLERANCE:
            lines[-1][1].append(w)
        else:
            lines.append((w["top"], [w]))
    out = []
    for top, ws in lines:
        cells: dict[str, list[str]] = {}
        for w in sorted(ws, key=lambda w: w["x0"]):
            cells.setdefault(_column(w["x0"]), []).append(w["text"])
        out.append((top, {k: " ".join(v) for k, v in cells.items()}))
    return out


def _normalize_spaces(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace(" - ", "-").replace(" -", "-").replace("- ", "-")).strip()


def flip_name(last_first: str) -> str:
    """'Harper Jr., Ron' -> 'Ron Harper Jr.'"""
    if "," not in last_first:
        return last_first.strip()
    last, first = last_first.split(",", 1)
    return f"{first.strip()} {last.strip()}"


def parse_report_pages(pages: list[list[dict]]) -> InjuryReport:
    """pages: one list of pdfplumber word dicts (text, x0, top) per page."""
    report_time = ""
    entries: list[InjuryEntry] = []
    not_submitted: list[str] = []
    ctx = {"game_date": "", "game_time": "", "matchup": "", "team": ""}

    for words in pages:
        lines = _group_lines(words)
        body = []
        for top, cells in lines:
            text = " ".join(cells.values())
            if text.startswith("Injury Report:"):
                report_time = text.removeprefix("Injury Report:").strip()
            elif text.startswith("Game Date") or re.fullmatch(r"Page \d+ of \d+", text):
                continue
            else:
                body.append((top, cells))

        anchors = [i for i, (_, c) in enumerate(body)
                   if c.get("status") in STATUSES or "NOT YET SUBMITTED" in c.get("reason", "")]
        # Attach each non-anchor reason line to the vertically nearest anchor.
        extra_reason: dict[int, list[tuple[float, str]]] = {i: [] for i in anchors}
        for i, (top, cells) in enumerate(body):
            if i in extra_reason or "reason" not in cells or not anchors:
                continue
            nearest = min(anchors, key=lambda a: abs(body[a][0] - top))
            extra_reason[nearest].append((top, cells["reason"]))

        for i in anchors:
            top, cells = body[i]
            for k in ctx:
                if cells.get(k):
                    ctx[k] = cells[k]
            if "NOT YET SUBMITTED" in cells.get("reason", "") and not cells.get("player"):
                not_submitted.append((ctx["matchup"], TEAM_ALIASES.get(ctx["team"], ctx["team"])))
                continue
            parts = sorted(extra_reason[i] + ([(top, cells["reason"])] if cells.get("reason") else []))
            entries.append(InjuryEntry(
                game_date=ctx["game_date"], game_time=ctx["game_time"], matchup=ctx["matchup"],
                team=TEAM_ALIASES.get(ctx["team"], ctx["team"]), player=flip_name(cells.get("player", "")), status=cells["status"],
                reason=_normalize_spaces(" ".join(t for _, t in parts)),
            ))
    return InjuryReport(report_time=report_time, entries=entries, not_submitted=not_submitted)


# ---- matching & impact --------------------------------------------------

def name_key(name: str) -> str:
    """Accent-, case- and punctuation-insensitive key: 'Nikola Vučević' == 'nikola vucevic'."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    tokens = re.sub(r"[^a-z ]", "", ascii_name.lower()).split()
    return "".join(t for t in tokens if t not in NAME_SUFFIXES)


def remove_players(rotation: list[PlayerSeason], pool: list[PlayerSeason],
                   absent_ids: set[int]) -> float:
    """Team rating with several players out at once; each gets a distinct replacement."""
    if not absent_ids:
        return minutes_weighted_rating(rotation)
    unavailable = set(absent_ids)
    overrides: dict[int, float] = {}
    for p in sorted((p for p in rotation if p.player_id in absent_ids), key=lambda p: p.mpg, reverse=True):
        eligible = [q for q in pool if q.player_id not in unavailable]
        repl, match = pick_replacement(p, rotation, eligible)
        rating = repl.rating if repl else REPLACEMENT_LEVEL_RATING
        if repl and not match:
            rating -= POSITION_MISMATCH_PENALTY
        overrides[p.player_id] = min(rating, p.rating)
        if repl:
            unavailable.add(repl.player_id)
    return minutes_weighted_rating(rotation, ratings=overrides)


def injury_impact(team_name: str, players: list[PlayerSeason], report: InjuryReport | None,
                  matchup: str) -> InjuryImpact:
    """matchup: "AWAY@HOME" as printed in the report. The PDF lists several days of games,
    so entries are filtered to this matchup."""
    starters, bench = select_rotation(players)
    rotation = starters + bench
    rotation_ids = {p.player_id for p in rotation}
    full = minutes_weighted_rating(rotation)
    notes: list[str] = []

    if report is None:
        return InjuryImpact(team_name, None, False, [], [], round(full, 2), round(full, 2), round(full, 2),
                            0.0, 0.0, 0, 0, ["no injury report available"])

    submitted = (matchup, team_name) not in report.not_submitted
    if not submitted:
        notes.append("team has not submitted its injury report yet")

    by_key = {name_key(p.name): p for p in players}
    listed, unmatched = [], []
    for e in (e for e in report.entries if e.team == team_name and e.matchup == matchup):
        p = by_key.get(name_key(e.player))
        if p is None:
            unmatched.append(f"{e.player} ({e.status})")
            continue
        listed.append(PlayerAbsence(p.player_id, p.name, e.status, e.reason, p.player_id in rotation_ids,
                                    round(p.mpg, 1), round(p.rating, 2)))
    if unmatched:
        notes.append("unmatched = listed players with no games this season (long-term out, two-way, "
                     "G League); their absence is already reflected in this season's stats and ratings")

    out_ids = {a.player_id for a in listed if a.status in EXPECTED_OUT}
    q_ids = {a.player_id for a in listed if a.status in UNCERTAIN}
    expected = remove_players(rotation, players, out_ids)
    worst = remove_players(rotation, players, out_ids | q_ids)
    return InjuryImpact(
        team=team_name, report_time=report.report_time, submitted=submitted,
        listed=listed, unmatched=unmatched,
        team_rating_full=round(full, 2), team_rating_expected=round(expected, 2),
        team_rating_worst=round(worst, 2),
        expected_delta=round(expected - full, 2), worst_delta=round(worst - full, 2),
        rotation_out=len(out_ids & rotation_ids), rotation_questionable=len(q_ids & rotation_ids),
        notes=notes,
    )
