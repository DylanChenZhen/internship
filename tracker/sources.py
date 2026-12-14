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
import logging
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote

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


def _pages(fetch_page, queries, step, limit, warn):
    """Collect pages, preserving successful reads if a later request fails.

    The server can impose a smaller page size than requested. Advance by
    what it actually returned, and prefer an advertised total to page size.
    An overlapping query can repeat an entire page from an earlier search.
    """
    out, complete = [], True
    for query in queries:
        offset, seen = 0, set()
        total = None
        try:
            while offset < limit:
                rows, count = fetch_page(query, offset)
                # Some endpoints supply a total only on the first page.
                if total is None and str(count).isdigit() and int(count) >= offset + len(rows):
                    total = int(count)
                if not rows:
                    if total is not None and offset < total:
                        raise http.FetchError("empty page before advertised total")
                    break
                if not all(isinstance(p, dict) for p in rows):
                    raise http.FetchError("malformed postings page")
                ids = {p.get("id_icims") or p.get("id") for p in rows}
                if not ids - seen:
                    raise http.FetchError("repeated page")
                seen.update(ids)
                out.extend(rows)
                offset += len(rows)
                if total is not None:
                    if offset >= total:
                        break
                elif len(rows) < step:
                    break
            else:
                raise http.FetchError("page limit reached")
        except http.FetchError as exc:
            if not out and (query == queries[-1] or exc.status == 429):
                raise
            warn("%s at offset %d: %s" % (query, offset, exc))
            complete = False
            if exc.status == 429:
                break
    return out, complete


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
    total = (data.get("meta") or {}).get("total")
    return out, not (isinstance(total, int) and len(out) < total)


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
        ext = p.get("id") or url.rstrip("/").removesuffix("/application").rsplit("/", 1)[-1]
        locations = [p.get("location")] + [
            s.get("location") for s in p.get("secondaryLocations") or [] if isinstance(s, dict)
        ]
        comp = p.get("compensation") if isinstance(p.get("compensation"), dict) else {}
        address = (p.get("address") or {}).get("postalAddress") or {}
        out.append({
            "id": "ashby:%s:%s" % (slug, ext),
            "title": (p.get("title") or "").strip(),
            "location": _join(locations) + (" (Remote)" if p.get("isRemote") and "remote" not in str(p.get("location")).lower() else ""),
            "country": address.get("addressCountry") or "",
            "url": url,
            "posted": _day(p.get("publishedAt")),
            "hint": p.get("employmentType") or "",
            "dept": _join([p.get("department"), p.get("team")], " / "),
            "pay": comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary"),
            "desc": p.get("descriptionPlain") or "",
        })
    return out, True


# ---------------------------------------------------------- SmartRecruiters

def smartrecruiters(board, warn=logging.warning):
    """Public postings API, up to 100 per page."""
    slug = board["slug"]

    def fetch_page(company, offset):
        data = http.get_json(
            "https://api.smartrecruiters.com/v1/companies/%s/postings?limit=100&offset=%d" % (company, offset)
        )
        return _rows(data, "content"), data.get("totalFound")

    rows, complete = _pages(fetch_page, [slug], 100, 3000, warn)
    out = []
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
            "hint": _join([p.get("employment_type"), p.get("experience")], " | "),
            "dept": p.get("department") or "",
            "desc": _clean(p.get("description")),
        })
    return out, True


def recruitee(board):
    """Public Recruitee careers site, including structured experience levels."""
    slug = board["slug"]
    data = http.get_json("https://%s.recruitee.com/api/offers/" % slug)
    out = []
    for p in _rows(data, "offers"):
        out.append({
            "id": "recruitee:%s:%s" % (slug, p.get("id")),
            "title": (p.get("title") or "").strip(),
            "location": p.get("location") or "",
            "url": p.get("careers_url") or "",
            "posted": _day(p.get("published_at")),
            "hint": _join([p.get("employment_type_code"), p.get("experience_code")], " | "),
            "dept": p.get("department") or "",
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


def amazon(board, warn=logging.warning):
    """The internship keyword and student category each find roles the other misses."""
    def fetch_page(query, offset):
        data = http.get_json(
            "https://www.amazon.jobs/en/search.json?%s&result_limit=100&offset=%d&sort=recent" % (query, offset)
        )
        if isinstance(data, dict) and data.get("error"):
            raise http.FetchError("Amazon search error")
        return _rows(data, "jobs"), data.get("hits")

    queries = ["base_query=intern", "business_category%5B%5D=studentprograms"]
    rows, _ = _pages(fetch_page, queries, 100, 1000, warn)
    out, seen = [], set()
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
        hint = ""
        if (str(p.get("is_intern")).lower() in ("true", "1")
                or (p.get("primary_search_label") == "studentprograms.team-internships-for-students"
                    and re.search(r"\b(?:engineer|scientist|developer)\b", p.get("title") or "", re.I))):
            hint = "Intern"
        elif p.get("primary_search_label") == "studentprograms.team-jobs-for-grads":
            hint = "Entry level"  # only keep technical titles

        out.append({
            "id": "amazon:amazon:%s" % ext,
            "title": (p.get("title") or "").strip(),
            "location": place,
            "url": ("https://www.amazon.jobs" + path) if path else "https://www.amazon.jobs/en/jobs/%s" % ext,
            "posted": _day(p.get("posted_date")),
            "hint": hint,
            "dept": p.get("job_category") or "",
            "desc": _clean(" ".join(str(p.get(k) or "") for k in
                                    ("description_short", "basic_qualifications", "preferred_qualifications"))),
        })
    return out, False  # even all pages of both searches are only part of the board


# ---------------------------------------------------------------- Eightfold

# Seconds between pages on pcsx sites. Microsoft's answers 429 by the third
# page at 5 s apart and took eleven pages at 15 s apart (December 2026).
PCSX_PACE = 15

def eightfold(board, warn=logging.warning):
    """Eightfold career sites (Microsoft, Netflix, ...): keyword searches."""
    host, domain = board["host"], board.get("domain", "")
    pcsx = board.get("style") == "pcsx"
    step = 10 if pcsx else 100

    def fetch_page(query, start):
        if pcsx:
            if start:
                time.sleep(PCSX_PACE)
            url = ("https://%s/api/pcsx/search?domain=%s&query=%s&start=%d&sort_by=timestamp"
                   % (host, domain, quote(query), start))
            # A 429 with no Retry-After clears within a minute or so: wait 10, 20, 30, 40 s.
            data = http.get_json(url, browser=True, retries=4)
            data = data.get("data") if isinstance(data, dict) else None
        else:
            url = ("https://%s/api/apply/v2/jobs?domain=%s&query=%s&num=%d&start=%d&sort_by=timestamp"
                   % (host, domain, quote(query), step, start))
            data = http.get_json(url, browser=True)
        return _rows(data, "positions"), data.get("count")

    rows, _ = _pages(fetch_page, board.get("queries") or ["intern"], step, 600, warn)
    out, seen = [], set()
    for p in rows:
        ext = p.get("id")
        if not ext or ext in seen:
            continue
        seen.add(ext)
        locations = p.get("locations") or [p.get("location")]
        link = p.get("canonicalPositionUrl") or p.get("positionUrl") or ""
        if link.startswith("/"):
            link = "https://%s%s" % (host, link)
        out.append({
            "id": "eightfold:%s:%s" % (board["slug"], ext),
            "title": (p.get("name") or "").strip(),
            "location": _join(str(x).replace(",", ", ").replace("  ", " ") for x in locations if x),
            "url": link or "https://%s/careers" % host,
            "posted": _day(p.get("postedTs") or p.get("t_create") or p.get("creationTs")),
            "hint": "",
            "dept": p.get("department") or "",
            "desc": _clean(p.get("job_description")),
        })
    return out, False  # a text search never proves a role is gone


READERS = {
    "greenhouse": greenhouse,
    "lever": lever,
    "ashby": ashby,
    "smartrecruiters": smartrecruiters,
    "rippling": rippling,
    "workable": workable,
    "recruitee": recruitee,
    "gem": gem,
    "pinpoint": pinpoint,
    "janestreet": janestreet,
    "amazon": amazon,
    "eightfold": eightfold,
}


def board_key(board) -> str:
    return "%s:%s" % (board["ats"], board["slug"])


def read(board, warn=logging.warning):
    """(postings, complete) for one registry entry. Report any gaps to warn."""
    reader = READERS.get(board.get("ats"))
    if reader is None:
        raise http.FetchError("no reader for %r" % board.get("ats"))
    if reader in (smartrecruiters, amazon, eightfold):
        postings, complete = reader(board, warn)
    else:
        postings, complete = reader(board)
        if not complete:
            warn("fewer postings than the board reported")
    usable = [p for p in postings if p.get("title") and p.get("url")
              and p["id"].rsplit(":", 1)[-1] not in ("", "None")]
    if postings and not usable:
        raise http.FetchError("no usable postings in nonempty response")
    if len(usable) < len(postings):
        warn("%d postings missing title, URL or ID" % (len(postings) - len(usable)))
        complete = False
    return usable, complete
