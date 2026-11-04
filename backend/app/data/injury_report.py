"""Locate, download and parse the latest official NBA injury report PDF.

The league publishes a new PDF every 15 minutes on game days at
    https://ak-static.cms.nba.com/referee/injury/Injury-Report_YYYY-MM-DD_HH_MMAM.pdf
(times are US Eastern). The season index page lists them, but can lag behind, so after reading
the index we also probe the next few 15-minute slots up to "now".
"""

from __future__ import annotations

import io
import logging
import re
from datetime import datetime, timedelta

import pdfplumber

from app.analysis.injuries import InjuryReport, parse_report_pages
from app.clock import now_et
from app.data.nba_client import DataUnavailableError, NBAClient

logger = logging.getLogger(__name__)

INDEX_URL = "https://official.nba.com/nba-injury-report-{season}-season/"
PDF_URL = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{stamp}.pdf"
STAMP_RE = re.compile(r"Injury-Report_(\d{4}-\d{2}-\d{2}_\d{2}_\d{2}[AP]M)\.pdf")
INDEX_TTL_SECONDS = 600
MAX_FORWARD_PROBES = 8


def stamp_to_dt(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%d_%I_%M%p")


def dt_to_stamp(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d_%I_%M%p")


def latest_listed_stamp(index_html: str) -> str | None:
    stamps = STAMP_RE.findall(index_html)
    return max(stamps, key=stamp_to_dt) if stamps else None


def find_latest_report_url(client: NBAClient, season: str) -> str | None:
    html = client.fetch_url(INDEX_URL.format(season=season), ttl_seconds=INDEX_TTL_SECONDS)
    stamp = latest_listed_stamp(html.decode("utf-8", "ignore")) if html else None
    if stamp is None:
        logger.warning("injury report index for %s lists no PDFs", season)
        return None

    best = stamp_to_dt(stamp)
    now = now_et().replace(tzinfo=None)
    probe = best + timedelta(minutes=15)
    for _ in range(MAX_FORWARD_PROBES):
        if probe > now:
            break
        # ttl 0 = always re-check (unpublished slots return 403); hits are cached, so the
        # download that follows is free.
        if client.fetch_url(PDF_URL.format(stamp=dt_to_stamp(probe)), ttl_seconds=0) is not None:
            best = probe
        probe += timedelta(minutes=15)
    return PDF_URL.format(stamp=dt_to_stamp(best))


def parse_pdf(data: bytes) -> InjuryReport:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        pages = [p.extract_words(keep_blank_chars=True, x_tolerance=1.5) for p in pdf.pages]
    return parse_report_pages(pages)


def load_latest_injury_report(client: NBAClient, season: str) -> tuple[InjuryReport | None, str | None]:
    """Returns (report, url). (None, None) if nothing could be found; failures are logged."""
    try:
        url = find_latest_report_url(client, season)
        if url is None:
            return None, None
        data = client.fetch_url(url)
        if data is None:
            client.failures.append(f"injury report {url} not found")
            return None, url
        return parse_pdf(data), url
    except DataUnavailableError:
        return None, None
