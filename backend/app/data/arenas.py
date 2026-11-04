"""Static arena locations for travel-distance estimates.

Coordinates are city-level (accurate to a few km), which is plenty for distance buckets.
UTC offsets are standard time; only the *difference* between two cities is used, and every
NBA market except Phoenix observes DST together, so the difference is stable within ~1 hour.
"""

from __future__ import annotations

# tricode -> (lat, lon, standard UTC offset)
TEAM_ARENAS: dict[str, tuple[float, float, int]] = {
    "ATL": (33.757, -84.396, -5),
    "BOS": (42.366, -71.062, -5),
    "BKN": (40.683, -73.975, -5),
    "CHA": (35.225, -80.839, -5),
    "CHI": (41.881, -87.674, -6),
    "CLE": (41.496, -81.688, -5),
    "DAL": (32.790, -96.810, -6),
    "DEN": (39.749, -105.008, -7),
    "DET": (42.341, -83.055, -5),
    "GSW": (37.768, -122.388, -8),
    "HOU": (29.751, -95.362, -6),
    "IND": (39.764, -86.156, -5),
    "LAC": (33.945, -118.343, -8),
    "LAL": (34.043, -118.267, -8),
    "MEM": (35.138, -90.051, -6),
    "MIA": (25.781, -80.188, -5),
    "MIL": (43.045, -87.917, -6),
    "MIN": (44.980, -93.276, -6),
    "NOP": (29.949, -90.082, -6),
    "NYK": (40.751, -73.993, -5),
    "OKC": (35.463, -97.515, -6),
    "ORL": (28.539, -81.384, -5),
    "PHI": (39.901, -75.172, -5),
    "PHX": (33.446, -112.071, -7),
    "POR": (45.532, -122.667, -8),
    "SAC": (38.580, -121.500, -8),
    "SAS": (29.427, -98.438, -6),
    "TOR": (43.643, -79.379, -5),
    "UTA": (40.768, -111.901, -7),
    "WAS": (38.898, -77.021, -5),
}

# Neutral-site cities that have hosted NBA games (international series, NBA Cup knockout).
NEUTRAL_CITIES: dict[str, tuple[float, float, int]] = {
    "Las Vegas": (36.103, -115.178, -8),
    "Mexico City": (19.403, -99.095, -6),
    "Paris": (48.839, 2.379, 1),
    "London": (51.503, 0.003, 0),
    "Berlin": (52.508, 13.443, 1),
    "Abu Dhabi": (24.467, 54.603, 4),
    "Quebec City": (46.829, -71.250, -5),
}


def location_for(home_tricode: str, arena_city: str | None, neutral: bool) -> tuple[float, float, int] | None:
    """Where a game is played. Neutral-site games use the arena city; unknown -> None."""
    if neutral:
        return NEUTRAL_CITIES.get(arena_city or "")
    return TEAM_ARENAS.get(home_tricode)
