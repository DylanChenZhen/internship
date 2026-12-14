"""Find candidate boards in a public internship list. Never publish third-party postings."""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import parse_qs, unquote, urlsplit

from . import classify, sources

LISTINGS = "https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/.github/scripts/listings.json"

_HOSTS = {
    "job-boards.greenhouse.io": "greenhouse",
    "boards.greenhouse.io": "greenhouse",
    "jobs.lever.co": "lever",
    "jobs.eu.lever.co": "lever",
    "jobs.ashbyhq.com": "ashby",
    "jobs.smartrecruiters.com": "smartrecruiters",
    "ats.rippling.com": "rippling",
    "apply.workable.com": "workable",
    "jobs.gem.com": "gem",
}

# Boards that only repeat postings already read from another board: "board": "the board it repeats".
SAME_AS = {
    "greenhouse:janestreet": "janestreet:janestreet",          # the same job ids as janestreet.com's own feed
    "greenhouse:atoms": "greenhouse:cssmerge",                 # Atoms posts the same roles on both
    "greenhouse:ctccampusboard": "greenhouse:chicagotradingcampus",
}


def board_from_url(url):
    """Recognize employer links that our readers support, including embedded forms."""
    if not isinstance(url, str):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.hostname or ""
    if parts.scheme != "https":
        return None
    ats = _HOSTS.get(host)
    slug = parts.path.strip("/").split("/")[0]
    if ats == "greenhouse" and slug == "embed":
        slug = parse_qs(parts.query).get("for", [""])[0]
    elif ats == "workable" and slug in ("j", "view"):
        return None  # short links contain no company
    elif not ats:
        match = re.fullmatch(r"([\w-]+)\.(recruitee\.com|pinpointhq\.com)", host)
        if not match:
            return None
        slug = match[1]
        ats = "recruitee" if match[2] == "recruitee.com" else "pinpoint"
    if not re.fullmatch(r"[\w.-]+(?:%20[\w.-]+)*", slug) or slug in (".", ".."):
        return None
    board = {"ats": ats, "slug": slug}
    if host == "jobs.eu.lever.co":
        board["eu"] = True
    return board


def candidates(listings, boards, today=None):
    """Group active listings by board, even when we already read another board at that firm."""
    if not isinstance(listings, list):
        raise ValueError("expected an array of listings")
    today = today or date.today()
    known = {unquote(sources.board_key(b)).casefold() for b in boards}
    known |= {copy for copy, original in SAME_AS.items() if original in known}
    found = {}
    for job in listings:
        if not isinstance(job, dict) or not job.get("active") or not job.get("is_visible", True):
            continue
        terms = [t for t in job.get("terms") or []
                 if isinstance(t, str) and re.fullmatch(r"(?:(?:Spring|Summer|Fall|Winter) )?20\d\d", t)]
        if classify.is_past(terms, today):
            continue
        board = board_from_url(job.get("url") or "")
        if not board:
            continue
        key = unquote(sources.board_key(board)).casefold()
        if key in known:
            continue
        name = " ".join(str(job.get("company_name") or board["slug"]).split())
        entry = found.setdefault(key, dict(board, name=name, urls=set()))
        entry["urls"].add(job["url"].split("?")[0] if "/embed/" not in job["url"] else job["url"])
    return sorted(found.values(), key=lambda b: (-len(b["urls"]), b["name"].casefold(), b["slug"]))
