"""One reader per kind of job board. Each takes a registry entry and returns
`(postings, complete)`.

A posting is a plain dict:

    id        "<ats>:<slug>:<the board's own id>"   stable, so dedup is free
    title     as the employer wrote it
    location  one display string ("; " between several)
    url       the employer's own page for the role
    posted    "YYYY-MM-DD" from the board, or None when it does not say
    hint      the board's structured employment type, when it has one
              ("Intern", "Internship", "Summer Internship", ...)
    dept      department / team, when the board has one
    pay       the board's own pay summary, when it publishes one
    desc      plain posting text when the list payload carries it for free
    company   only when one board lists several employers

`complete` is False when the reader may not have seen every posting (a capped
search, a first page). Roles are never closed on the strength of an
incomplete read.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime, timezone

from . import http

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")


def _clean(text) -> str:
    return _WS.sub(" ", html.unescape(_TAG.sub(" ", str(text or "")))).strip()


def _day(value):
    """Anything date-like -> 'YYYY-MM-DD', or None."""
    if value in (None, "", 0):
        return None
    if isinstance(value, (int, float)):
        ts = value / 1000.0 if value > 1e11 else float(value)
        try:
            return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")
        except (ValueError, OSError, OverflowError):
            return None
    text = str(value).strip()
    m = re.match(r"\d{4}-\d{2}-\d{2}", text)
    if m:
        return m.group(0)
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _join(parts, sep="; ") -> str:
    seen = []
    for part in parts:
        part = _WS.sub(" ", str(part or "")).strip()
        if part and part not in seen:
            seen.append(part)
    return sep.join(seen)


def _rows(data, key):
    rows = data.get(key) if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise http.FetchError("unexpected response shape")
    return rows


# --------------------------------------------------------------- Greenhouse

def greenhouse(board):
    """Public board API. One request, the whole board, real publish dates."""
    slug = board["slug"]
    data = http.get_json("https://boards-api.greenhouse.io/v1/boards/%s/jobs" % slug)
    out = []
    for p in _rows(data, "jobs"):
        loc = p.get("location")
        hints = []
        for m in p.get("metadata") or []:
            if not isinstance(m, dict):
                continue
            if re.search(r"type|commitment|level|program|category|term", str(m.get("name") or ""), re.I):
                value = m.get("value")
                if isinstance(value, str):
                    hints.append(value)
                elif isinstance(value, list):
                    hints.extend(v for v in value if isinstance(v, str))
        out.append({
            "id": "greenhouse:%s:%s" % (slug, p.get("id")),
            "title": (p.get("title") or "").strip(),
            "location": (loc.get("name") if isinstance(loc, dict) else "") or "",
            "url": p.get("absolute_url") or "",
            "posted": _day(p.get("first_published")),
            "hint": _join(hints, " | "),
        })
    return out, True


# -------------------------------------------------------------------- Lever

def lever(board):
    """Public postings API. One request; text and pay come with it."""
    slug = board["slug"]
    host = "api.eu.lever.co" if board.get("eu") else "api.lever.co"
    data = http.get_json("https://%s/v0/postings/%s?mode=json" % (host, slug))
    if not isinstance(data, list):
        raise http.FetchError("unexpected response shape")
    out = []
    for p in data:
        cat = p.get("categories") or {}
        locations = cat.get("allLocations") or [cat.get("location")]
        pay = None
        rng = p.get("salaryRange")
        if isinstance(rng, dict) and rng.get("min") and rng.get("max"):
            unit = (rng.get("interval") or "").lower()
            unit = "/hr" if "hour" in unit else "/yr" if "year" in unit else "/mo" if "month" in unit else ""
            lo, hi = int(rng["min"]), int(rng["max"])
            band = "{:,}".format(lo) if lo == hi else "{:,}–{:,}".format(lo, hi)
            pay = "%s %s%s" % (band, rng.get("currency") or "USD", unit)
        lists = " ".join(
            "%s %s" % (b.get("text") or "", _clean(b.get("content")))
            for b in p.get("lists") or [] if isinstance(b, dict)
        )
        out.append({
            "id": "lever:%s:%s" % (slug, p.get("id")),
            "title": (p.get("text") or "").strip(),
            "location": _join(locations),
            "url": p.get("hostedUrl") or p.get("applyUrl") or "",
            "posted": _day(p.get("createdAt")),
            "hint": cat.get("commitment") or "",
            "dept": _join([cat.get("department"), cat.get("team")], " / "),
            "pay": pay,
            "desc": _join([p.get("descriptionPlain"), lists, p.get("additionalPlain")], " "),
        })
    return out, True


# -------------------------------------------------------------------- Ashby

def ashby(board):
    """Public job-board API. One request; employment type is structured."""
    slug = board["slug"]
    data = http.get_json(
        "https://api.ashbyhq.com/posting-api/job-board/%s?includeCompensation=true" % slug
    )
    out = []
    for p in _rows(data, "jobs"):
        if p.get("isListed") is False:
            continue
        url = p.get("jobUrl") or p.get("applyUrl") or ""
        ext = p.get("id") or url.rstrip("/").rsplit("/", 1)[-1]
        locations = [p.get("location")] + [
            s.get("location") for s in p.get("secondaryLocations") or [] if isinstance(s, dict)
        ]
        comp = p.get("compensation") if isinstance(p.get("compensation"), dict) else {}
        out.append({
            "id": "ashby:%s:%s" % (slug, ext),
            "title": (p.get("title") or "").strip(),
            "location": _join(locations) + (" (Remote)" if p.get("isRemote") and "remote" not in str(p.get("location")).lower() else ""),
            "url": url,
            "posted": _day(p.get("publishedAt")),
            "hint": p.get("employmentType") or "",
            "dept": _join([p.get("department"), p.get("team")], " / "),
            "pay": comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary"),
            "desc": p.get("descriptionPlain") or "",
        })
    return out, True


# ---------------------------------------------------------- SmartRecruiters

def smartrecruiters(board):
    """Public postings API, 100 per page."""
    slug = board["slug"]
    out, offset, complete = [], 0, False
    while offset < 3000:
        data = http.get_json(
            "https://api.smartrecruiters.com/v1/companies/%s/postings?limit=100&offset=%d" % (slug, offset)
        )
        rows = _rows(data, "content")
        for p in rows:
            loc = p.get("location") or {}
            place = loc.get("fullLocation") or _join(
                [loc.get("city"), loc.get("region"), (loc.get("country") or "").upper()], ", "
            )
            if loc.get("remote") and "remote" not in place.lower():
                place += " (Remote)"
            out.append({
                "id": "smartrecruiters:%s:%s" % (slug, p.get("id")),
                "title": (p.get("name") or "").strip(),
                "location": place,
                "url": "https://jobs.smartrecruiters.com/%s/%s" % (slug, p.get("id")),
                "posted": _day(p.get("releasedDate")),
                "hint": _join([(p.get("typeOfEmployment") or {}).get("label"),
                               (p.get("experienceLevel") or {}).get("label")], " | "),
                "dept": (p.get("department") or {}).get("label") or "",
            })
        offset += 100
        total = data.get("totalFound")
        if len(rows) < 100 or (isinstance(total, int) and offset >= total):
            complete = True
            break
    return out, complete


# ----------------------------------------------- Rippling, Workable, Gem, Pinpoint

def rippling(board):
    """Rippling's public board API. It publishes no posting date."""
    slug = board["slug"]
    data = http.get_json("https://api.rippling.com/platform/api/ats/v1/board/%s/jobs" % slug)
    if not isinstance(data, list):
        raise http.FetchError("unexpected response shape")
    out = []
    for p in data:
        out.append({
            "id": "rippling:%s:%s" % (slug, p.get("uuid")),
            "title": (p.get("name") or "").strip(),
            "location": ((p.get("workLocation") or {}).get("label") or "").strip(),
            "url": p.get("url") or "",
            "posted": None,
            "hint": "",
            "dept": ((p.get("department") or {}).get("label") or "").strip(),
        })
    return out, True


def workable(board):
    """Workable's public widget API."""
    slug = board["slug"]
    data = http.get_json("https://apply.workable.com/api/v1/widget/accounts/%s?details=true" % slug)
    out = []
    for p in _rows(data, "jobs"):
        place = _join([p.get("city"), p.get("state"), p.get("country")], ", ")
        if p.get("telecommuting") and "remote" not in place.lower():
            place = (place + " (Remote)").strip()
        out.append({
            "id": "workable:%s:%s" % (slug, p.get("shortcode")),
            "title": (p.get("title") or "").strip(),
            "location": place,
            "url": p.get("url") or p.get("shortlink") or "",
            "posted": _day(p.get("published_on") or p.get("created_at")),
            "hint": p.get("employment_type") or "",
            "dept": p.get("department") or "",
            "desc": _clean(p.get("description")),
        })
    return out, True


def gem(board):
    """Gem's public job-board API."""
    slug = board["slug"]
    data = http.get_json("https://api.gem.com/job_board/v0/%s/job_posts/" % slug)
    if not isinstance(data, list):
        raise http.FetchError("unexpected response shape")
    out = []
    for p in data:
        loc = p.get("location")
        depts = [d.get("name") for d in p.get("departments") or [] if isinstance(d, dict)]
        out.append({
            "id": "gem:%s:%s" % (slug, p.get("id")),
            "title": (p.get("title") or "").strip(),
            "location": (loc.get("name") if isinstance(loc, dict) else "") or "",
            "url": p.get("absolute_url") or "",
            "posted": _day(p.get("first_published_at")),
            "hint": (p.get("employment_type") or "").replace("_", " "),
            "dept": _join(depts, " / "),
            "desc": p.get("content_plain") or _clean(p.get("content")),
        })
    return out, True


def pinpoint(board):
    """Pinpoint's public postings feed."""
    slug = board["slug"]
    data = http.get_json("https://%s.pinpointhq.com/postings.json" % slug)
    out = []
    for p in _rows(data, "data"):
        loc = p.get("location") if isinstance(p.get("location"), dict) else {}
        job = p.get("job") if isinstance(p.get("job"), dict) else {}
        dept = job.get("department") if isinstance(job.get("department"), dict) else {}
        out.append({
            "id": "pinpoint:%s:%s" % (slug, p.get("id")),
            "title": (p.get("title") or "").strip(),
            "location": _join([loc.get("name") or loc.get("city"), loc.get("province")], ", "),
            "url": p.get("url") or "",
            "posted": None,
            "hint": p.get("employment_type_text") or "",
            "dept": dept.get("name") or "",
            "pay": p.get("compensation") if p.get("compensation_visible") else None,
            "desc": _clean(" ".join(str(p.get(k) or "") for k in
                                    ("description", "key_responsibilities", "skills_knowledge_expertise"))),
        })
    return out, True


# -------------------------------------------------------------- Jane Street

_JS_CITY = {
    "NYC": "New York, NY", "LDN": "London, United Kingdom", "HKG": "Hong Kong",
    "SGP": "Singapore", "AMS": "Amsterdam, Netherlands", "CHI": "Chicago, IL",
}


def janestreet(board):
    """Jane Street publishes every open role as one JSON file."""
    data = http.get_json("https://www.janestreet.com/jobs/main.json", browser=True)
    if not isinstance(data, list):
        raise http.FetchError("unexpected response shape")
    out = []
    for p in data:
        out.append({
            "id": "janestreet:janestreet:%s" % p.get("id"),
            "title": (p.get("position") or "").strip(),
            "location": _JS_CITY.get(p.get("city"), p.get("city") or ""),
            "url": "https://www.janestreet.com/join-jane-street/position/%s/" % p.get("id"),
            "posted": None,
            "hint": p.get("availability") or "",
            "dept": _join([p.get("category"), p.get("team")], " / "),
            "desc": _clean(p.get("overview")),
        })
    return out, True


# ------------------------------------------------------------------- Amazon

_US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire",
    "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee",
    "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming", "DC": "District of Columbia",
}


def amazon(board):
    """amazon.jobs search JSON. A text search, so capped and incomplete."""
    out, complete, seen = [], False, set()
    for offset in range(0, 1000, 100):
        data = http.get_json(
            "https://www.amazon.jobs/en/search.json?base_query=intern&result_limit=100"
            "&offset=%d&sort=recent" % offset
        )
        rows = _rows(data, "jobs")
        for p in rows:
            ext = p.get("id_icims") or p.get("id")
            if not ext or ext in seen:
                continue
            seen.add(ext)
            city, state = (p.get("city") or "").strip(), (p.get("state") or "").strip()
            country = (p.get("country_code") or "").strip().upper()
            # The structured fields are right where `normalized_location` is
            # sometimes not, and a bare "CA" would read as California.
            if country in ("US", "USA") and city and state:
                place = "%s, %s, USA" % (city, state.upper() if state.upper() in _US_STATES else state)
            else:
                place = p.get("normalized_location") or p.get("location") or ""
            path = p.get("job_path") or ""
            out.append({
                "id": "amazon:amazon:%s" % ext,
                "title": (p.get("title") or "").strip(),
                "location": place,
                "url": ("https://www.amazon.jobs" + path) if path else "https://www.amazon.jobs/en/jobs/%s" % ext,
                "posted": _day(p.get("posted_date")),
                "hint": "Intern" if str(p.get("is_intern")).lower() in ("true", "1") else "",
                "dept": p.get("job_category") or "",
                "desc": _clean(" ".join(str(p.get(k) or "") for k in
                                        ("description_short", "basic_qualifications", "preferred_qualifications"))),
            })
        if len(rows) < 100 or offset + 100 >= int(data.get("hits") or 0):
            complete = True
            break
    return out, complete


# ---------------------------------------------------------------- Eightfold

def eightfold(board):
    """Eightfold career sites (Microsoft, Netflix, ...): a text search."""
    host, domain = board["host"], board.get("domain", "")
    style = board.get("style", "v2")
    out, seen = [], set()
    for query in board.get("queries") or ["intern"]:
        start, step = 0, 100 if style == "v2" else 10
        while start < 600:
            if style == "pcsx":
                url = ("https://%s/api/pcsx/search?domain=%s&query=%s&start=%d&sort_by=timestamp"
                       % (host, domain, query.replace(" ", "%20"), start))
                data = http.get_json(url, browser=True)
                data = data.get("data") if isinstance(data, dict) else None
                rows = _rows(data, "positions")
            else:
                url = ("https://%s/api/apply/v2/jobs?domain=%s&query=%s&num=%d&start=%d&sort_by=timestamp"
                       % (host, domain, query.replace(" ", "%20"), step, start))
                rows = _rows(http.get_json(url, browser=True), "positions")
            fresh = 0
            for p in rows:
                ext = p.get("id")
                if not ext or ext in seen:
                    continue
                seen.add(ext)
                fresh += 1
                locations = p.get("locations") or [p.get("location")]
                link = p.get("canonicalPositionUrl") or p.get("positionUrl") or ""
                if link.startswith("/"):
                    link = "https://%s%s" % (host, link)
                out.append({
                    "id": "eightfold:%s:%s" % (board["slug"], ext),
                    "title": (p.get("name") or "").strip(),
                    "location": _join(str(x).replace(",", ", ").replace("  ", " ") for x in locations[:4] if x),
                    "url": link or "https://%s/careers" % host,
                    "posted": _day(p.get("postedTs") or p.get("t_create") or p.get("creationTs")),
                    "hint": "",
                    "dept": p.get("department") or "",
                    "desc": _clean(p.get("job_description")),
                })
            start += len(rows) or step
            if not rows or not fresh or len(rows) < step:
                break
    return out, False  # a text search never proves a role is gone


READERS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "rippling": rippling,
    "workable": workable,
    "gem": gem,
    "pinpoint": pinpoint,
    "janestreet": janestreet,
    "amazon": amazon,
    "eightfold": eightfold,
}


def board_key(board) -> str:
    return "%s:%s" % (board["ats"], board["slug"])


def read(board):
    """(postings, complete) for one registry entry."""
    reader = READERS.get(board.get("ats"))
    if reader is None:
        raise http.FetchError("no reader for %r" % board.get("ats"))
    postings, complete = reader(board)
    return [p for p in postings if p.get("title") and p.get("url")], complete
