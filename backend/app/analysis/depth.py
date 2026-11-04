"""Squad depth analysis. Pure functions only: no I/O, no LLM.

Rating metric: PIE (Player Impact Estimate, NBA.com) scaled x100.
  PIE = a player's share of all positive box-score events while on the floor, so it is
  pace-neutral, comparable across teams, and published per player by stats.nba.com
  (nba_api gives it directly). A team's five players on the floor average ~10 by construction.
  BPM/RAPM are not available from nba_api, and PER is not published there either.

Early-season shrinkage:
  rating = (cur_min * cur_PIE + w * prior_PIE) / (cur_min + w),  w = min(PRIOR_WEIGHT_MINUTES, prior_min)
  i.e. last season counts as up to 300 "virtual minutes". Players with no prior season are shrunk
  toward NO_PRIOR_RATING with a smaller weight. The prior's influence fades as minutes accumulate
  (~13% after 2000 minutes). Bench net rating is blended the same way, weighted in games.

Rotation (7 players) = the *full-strength* rotation; today's availability is the injury module's job.
  eligible = appeared in >= ROTATION_MIN_GP_SHARE of team games (filters cameo / long-term-absent players)
  starters = top 5 by minutes per game among eligible players who started >= half their games,
             topped up by MPG from the rest if fewer than 5 qualify (e.g. no games-started data)
  bench    = next 2 by minutes per game
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

POSITIONS = ("G", "F", "C")

ROTATION_STARTERS = 5
ROTATION_BENCH = 2
ROTATION_MIN_GP_SHARE = 0.25
STARTER_MIN_GS_SHARE = 0.5

# A player is at full confidence once he has logged this many minutes this season.
FULL_CONFIDENCE_MINUTES = 300.0
# Players below this many total minutes are not trusted as absence replacements.
MIN_REPLACEMENT_MINUTES = 30.0
# A high-minute player who appeared in fewer than this share of games is treated as an absent
# regular (injured/returning), not as a bench replacement.
MISSING_REGULAR_GP_SHARE = 0.5
# Rating assumed for a replacement when nobody on the roster qualifies (end-of-bench PIE level).
REPLACEMENT_LEVEL_RATING = 7.0
# A non-starter needs at least this many minutes per game to count as a positional backup.
BACKUP_MIN_MPG = 10.0

# Shrinkage toward last season (see module docstring).
PRIOR_WEIGHT_MINUTES = 300.0
NO_PRIOR_RATING = 8.0         # typical rotation-fringe PIE, used for rookies / no prior season
NO_PRIOR_WEIGHT_MINUTES = 100.0
# Subtracted from a replacement's rating when he doesn't share a position with the absent player
# (a center filling a wing's minutes is not as effective as his own PIE suggests).
POSITION_MISMATCH_PENALTY = 1.5
PRIOR_WEIGHT_GAMES = 10.0     # last season's bench net rating counts as this many games

# depth_score scaling (all in PIE x100 points or net-rating points).
DROP_OFF_ZERO = 8.0           # starter avg - bench avg at which the drop-off component hits 0
BENCH_RATING_FLOOR = 5.0      # bench avg rating mapped to 0
BENCH_RATING_CEIL = 12.0      # bench avg rating mapped to 1 (starter-quality bench)
BENCH_NET_RANGE = 10.0        # bench net rating of -10 -> 0, +10 -> 1
WORST_ABSENCE_ZERO = 3.0      # single-player loss (team rating points) at which resilience hits 0

DEPTH_WEIGHTS = {
    "drop_off": 0.30,
    "bench_quality": 0.20,
    "bench_net": 0.20,
    "resilience": 0.20,
    "coverage": 0.10,
}


@dataclass(frozen=True)
class PlayerSeason:
    player_id: int
    name: str
    positions: frozenset[str]  # subset of POSITIONS, e.g. {"G", "F"} for "G-F"
    games_played: int
    games_started: int
    minutes: float              # season total
    points: float               # season total
    rating: float               # PIE x100, after shrinkage toward prior season (used everywhere)
    raw_rating: float | None = None    # this season's PIE x100 before shrinkage
    prior_rating: float | None = None  # last season's PIE x100 (None = no prior season)

    @property
    def mpg(self) -> float:
        return self.minutes / self.games_played if self.games_played else 0.0


@dataclass
class PlayerDepthRow:
    player_id: int
    name: str
    role: str                   # "starter" | "bench"
    positions: list[str]
    games_played: int
    mpg: float
    rating: float
    raw_rating: float | None
    prior_rating: float | None
    confidence: float
    confidence_label: str


@dataclass
class AbsenceSimulation:
    player_id: int
    name: str
    replacement_id: int | None
    replacement_name: str
    replacement_rating: float   # effective rating used, after any mismatch penalty
    positional_match: bool
    mismatch_penalty: float
    capped: bool                # replacement rated above the absent player; capped at his rating
    team_rating_before: float
    team_rating_after: float
    delta: float                # after - before (negative = team gets worse)
    confidence: float


@dataclass
class PositionCoverage:
    position: str
    starters: list[str]
    backups: list[str]
    has_backup: bool


@dataclass
class DepthReport:
    team: str
    season: str
    rotation: list[PlayerDepthRow]
    starters_avg_rating: float
    bench_avg_rating: float | None
    drop_off: float | None
    team_rating: float
    rotation_minutes_share: float
    rotation_points_share: float
    bench_net_rating: float | None
    coverage: list[PositionCoverage]
    absences: list[AbsenceSimulation]
    components: dict[str, float]
    depth_score: float
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


# ---- building blocks ----------------------------------------------------

def parse_positions(raw: str | None) -> frozenset[str]:
    """'G-F' -> {'G', 'F'}. Unknown/empty -> empty set."""
    if not raw:
        return frozenset()
    return frozenset(p for p in raw.upper().replace(" ", "").split("-") if p in POSITIONS)


def blend_rating(cur_rating: float, cur_minutes: float,
                 prior_rating: float | None, prior_minutes: float = 0.0) -> float:
    """Shrink this season's rating toward last season's, weighted by minutes."""
    if prior_rating is None or prior_minutes <= 0:
        prior_rating, weight = NO_PRIOR_RATING, NO_PRIOR_WEIGHT_MINUTES
    else:
        weight = min(PRIOR_WEIGHT_MINUTES, prior_minutes)
    return (cur_minutes * cur_rating + weight * prior_rating) / (cur_minutes + weight)


def blend_net_rating(cur: float | None, cur_games: int, prior: float | None) -> float | None:
    """Shrink a team net rating toward last season's, weighted by games."""
    if cur is None:
        return prior
    if prior is None:
        return cur
    return (cur_games * cur + PRIOR_WEIGHT_GAMES * prior) / (cur_games + PRIOR_WEIGHT_GAMES)


def confidence(player: PlayerSeason) -> float:
    return round(min(1.0, player.minutes / FULL_CONFIDENCE_MINUTES), 2)


def confidence_label(value: float) -> str:
    if value >= 0.8:
        return "high"
    if value >= 0.4:
        return "medium"
    return "low"


def select_rotation(players: list[PlayerSeason]) -> tuple[list[PlayerSeason], list[PlayerSeason]]:
    team_games = max((p.games_played for p in players), default=0)
    eligible = sorted((p for p in players
                       if p.games_played > 0 and p.games_played >= ROTATION_MIN_GP_SHARE * team_games),
                      key=lambda p: p.mpg, reverse=True)
    starters = [p for p in eligible if p.games_started >= STARTER_MIN_GS_SHARE * p.games_played]
    starters = starters[:ROTATION_STARTERS]
    rest = [p for p in eligible if p not in starters]
    starters += rest[:ROTATION_STARTERS - len(starters)]
    rest = [p for p in eligible if p not in starters]
    return starters, rest[:ROTATION_BENCH]


def minutes_weighted_rating(players: list[PlayerSeason], ratings: dict[int, float] | None = None,
                            minutes: dict[int, float] | None = None) -> float:
    """Team rating = per-game-minutes-weighted average rating of the given players.

    `ratings`/`minutes` override individual values (used by the absence simulation).
    """
    ratings = ratings or {}
    minutes = minutes or {}
    total_min = sum(minutes.get(p.player_id, p.mpg) for p in players)
    if total_min == 0:
        return 0.0
    weighted = sum(ratings.get(p.player_id, p.rating) * minutes.get(p.player_id, p.mpg) for p in players)
    return weighted / total_min


def _avg(values: list[float]) -> float:
    return sum(values) / len(values)


def _clamp01(x: float) -> float:
    return max(0.0, min(1.0, x))


def pick_replacement(absent: PlayerSeason, rotation: list[PlayerSeason],
                     pool: list[PlayerSeason]) -> tuple[PlayerSeason | None, bool]:
    """Highest-minute non-rotation player who shares a position with `absent`.

    Players who average more minutes than the lightest rotation player *and* missed most games
    are excluded: they are rotation-calibre players who were out (e.g. a star back from injury),
    not bench depth. Falls back to any eligible non-rotation player, then to None (replacement level).
    Returns (player, positional_match).
    """
    rotation_ids = {p.player_id for p in rotation}
    lightest_mpg = min(p.mpg for p in rotation)
    team_games = max(p.games_played for p in rotation)

    def is_missing_regular(p: PlayerSeason) -> bool:
        return p.mpg > lightest_mpg and p.games_played < MISSING_REGULAR_GP_SHARE * team_games

    candidates = sorted(
        (p for p in pool
         if p.player_id not in rotation_ids
         and p.minutes >= MIN_REPLACEMENT_MINUTES
         and not is_missing_regular(p)),
        key=lambda p: p.minutes, reverse=True,
    )
    for p in candidates:
        if p.positions & absent.positions:
            return p, True
    return (candidates[0], False) if candidates else (None, False)


def simulate_absence(absent: PlayerSeason, rotation: list[PlayerSeason],
                     pool: list[PlayerSeason]) -> AbsenceSimulation:
    """Absent player's minutes go entirely to the replacement; everyone else is unchanged.

    An out-of-position replacement plays at (rating - POSITION_MISMATCH_PENALTY). The effective
    rating is then capped at the absent player's: the coach chose to give him those minutes over
    the replacement, so we never model a single absence as making the team better.
    """
    before = minutes_weighted_rating(rotation)
    replacement, match = pick_replacement(absent, rotation, pool)
    penalty = POSITION_MISMATCH_PENALTY if replacement and not match else 0.0
    uncapped = (replacement.rating if replacement else REPLACEMENT_LEVEL_RATING) - penalty
    repl_rating = min(uncapped, absent.rating)
    after = minutes_weighted_rating(rotation, ratings={absent.player_id: repl_rating})
    conf = min(confidence(absent), confidence(replacement)) if replacement else confidence(absent) * 0.5
    return AbsenceSimulation(
        player_id=absent.player_id,
        name=absent.name,
        replacement_id=replacement.player_id if replacement else None,
        replacement_name=replacement.name if replacement else "replacement-level",
        replacement_rating=round(repl_rating, 2),
        positional_match=match,
        mismatch_penalty=penalty,
        capped=uncapped > absent.rating,
        team_rating_before=round(before, 2),
        team_rating_after=round(after, 2),
        delta=round(after - before, 2),
        confidence=round(conf, 2),
    )


def position_coverage(starters: list[PlayerSeason], pool: list[PlayerSeason]) -> list[PositionCoverage]:
    starter_ids = {p.player_id for p in starters}
    backups_pool = [p for p in pool if p.player_id not in starter_ids and p.mpg >= BACKUP_MIN_MPG]
    out = []
    for pos in POSITIONS:
        s = [p.name for p in starters if pos in p.positions]
        b = [p.name for p in backups_pool if pos in p.positions]
        out.append(PositionCoverage(position=pos, starters=s, backups=b, has_backup=bool(b)))
    return out


def depth_components(drop_off: float | None, bench_avg: float | None, bench_net: float | None,
                     worst_absence_delta: float, coverage: list[PositionCoverage]) -> dict[str, float]:
    """Each component is in [0, 1]. Missing inputs score a neutral 0.5."""
    return {
        "drop_off": 0.5 if drop_off is None else _clamp01(1 - drop_off / DROP_OFF_ZERO),
        "bench_quality": 0.5 if bench_avg is None else _clamp01(
            (bench_avg - BENCH_RATING_FLOOR) / (BENCH_RATING_CEIL - BENCH_RATING_FLOOR)),
        "bench_net": 0.5 if bench_net is None else _clamp01((bench_net + BENCH_NET_RANGE) / (2 * BENCH_NET_RANGE)),
        "resilience": _clamp01(1 - abs(min(0.0, worst_absence_delta)) / WORST_ABSENCE_ZERO),
        "coverage": sum(c.has_backup for c in coverage) / len(coverage),
    }


def depth_score(components: dict[str, float]) -> float:
    """depth_score = 100 * sum(weight_k * component_k), weights in DEPTH_WEIGHTS (sum to 1)."""
    return round(100 * sum(DEPTH_WEIGHTS[k] * components[k] for k in DEPTH_WEIGHTS), 1)


# ---- entry point --------------------------------------------------------

def analyze_depth(team: str, season: str, players: list[PlayerSeason],
                  bench_net_rating: float | None = None) -> DepthReport:
    """Full depth report for one team. `players` = everyone on the current roster with stats."""
    warnings: list[str] = []
    starters, bench = select_rotation(players)
    if len(starters) < ROTATION_STARTERS:
        raise ValueError(f"{team}: only {len(starters)} players with games played; cannot build a rotation")
    if len(bench) < ROTATION_BENCH:
        warnings.append(f"only {len(bench)} bench players with minutes")
    if all(p.games_started == 0 for p in starters):
        warnings.append("no games-started data; starters chosen by minutes")
    if bench_net_rating is None:
        warnings.append("bench net rating unavailable; component scored neutral")

    rotation = starters + bench
    rows = [
        PlayerDepthRow(
            player_id=p.player_id, name=p.name, role="starter" if p in starters else "bench",
            positions=sorted(p.positions), games_played=p.games_played, mpg=round(p.mpg, 1),
            rating=round(p.rating, 2),
            raw_rating=round(p.raw_rating, 2) if p.raw_rating is not None else None,
            prior_rating=round(p.prior_rating, 2) if p.prior_rating is not None else None,
            confidence=confidence(p), confidence_label=confidence_label(confidence(p)),
        )
        for p in rotation
    ]
    low_conf = [r.name for r in rows if r.confidence_label == "low"]
    if low_conf:
        warnings.append(f"low-sample rotation players: {', '.join(low_conf)}")

    starters_avg = _avg([p.rating for p in starters])
    bench_avg = _avg([p.rating for p in bench]) if bench else None
    drop_off = starters_avg - bench_avg if bench_avg is not None else None

    total_min = sum(p.minutes for p in players)
    total_pts = sum(p.points for p in players)
    min_share = sum(p.minutes for p in rotation) / total_min if total_min else 0.0
    pts_share = sum(p.points for p in rotation) / total_pts if total_pts else 0.0

    coverage = position_coverage(starters, players)
    absences = [simulate_absence(p, rotation, players) for p in rotation]
    worst = min(a.delta for a in absences)

    components = depth_components(drop_off, bench_avg, bench_net_rating, worst, coverage)
    return DepthReport(
        team=team,
        season=season,
        rotation=rows,
        starters_avg_rating=round(starters_avg, 2),
        bench_avg_rating=round(bench_avg, 2) if bench_avg is not None else None,
        drop_off=round(drop_off, 2) if drop_off is not None else None,
        team_rating=round(minutes_weighted_rating(rotation), 2),
        rotation_minutes_share=round(min_share, 3),
        rotation_points_share=round(pts_share, 3),
        bench_net_rating=round(bench_net_rating, 1) if bench_net_rating is not None else None,
        coverage=coverage,
        absences=absences,
        components={k: round(v, 3) for k, v in components.items()},
        depth_score=depth_score(components),
        warnings=warnings,
    )
