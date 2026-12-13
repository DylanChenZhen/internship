"""Programs: dated opportunities that are not job postings.

Two sources:

  data/programs.json   a hand-checked file. Every entry carries the day it was
                       verified against the organiser's own page and a quote
                       from that page, so a reader can tell how fresh it is.
  Jane Street          publishes its programs as data; that feed is read each
                       day, so its sessions and deadlines are always current.

Whether a program is open is worked out from its dates on the day of the
build, never stored. Where there is no date to go on ("open, no deadline",
"not announced yet") the answer rests on the last hand check, so it expires:
after a while such an entry is shown as unconfirmed instead of as fact.
"""

from __future__ import annotations

import html
import re
from datetime import date

from . import http

TRACKS = ("insight", "startup", "research")
YEARS = ("hs", "first-year", "sophomore", "junior", "senior", "grad", "any")
DATE_STATES = ("announced", "not_yet_announced", "closed_for_cycle", "rolling")
STATUSES = ("open", "upcoming", "rolling", "tba", "unconfirmed", "closed")     # in the order the site lists them

# How long a hand check is trusted when no date backs it up.
TRUST_DAYS = 60          # "open, no deadline given" and "dates not announced yet"
TRUST_DAYS_LONG = 240    # "open all year" and "closed for this cycle": after this the next cycle is likely out

JS_PAGE = "https://www.janestreet.com/join-jane-street/programs-and-events/"
JS_FEED = "https://www.janestreet.com/jobs/programs-endpoint.json"
_JS_OFFICE = {"NYC": "New York", "LDN": "London", "HKG": "Hong Kong", "SGP": "Singapore",
              "SF": "San Francisco", "OFF-SITE": "Virtual"}
_JS_RESEARCH = ("research", "fellowship")
_CARD = re.compile(
    r'<a href="(/join-jane-street/programs-and-events/[^"]+)"[^>]*>\s*<div class="program-card[^"]*">(.*?)</a>', re.S)

# What the site shows for one program. Provenance stays in data/programs.json.
SITE_KEYS = ("id", "name", "org", "track", "type", "fields", "topics", "audience", "years", "restrictions",
             "summary", "location", "duration", "award", "url", "apply_url", "opens", "deadline",
             "program_dates", "cycle", "typical", "note", "verified_at", "sessions", "live", "secondhand")


def _text(fragment):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment or ""))).strip()


def years_from(text):
    """Class years a description names."""
    text = text or ""
    out = []
    if re.search(r"high school", text, re.I):
        out.append("hs")
    if re.search(r"first[- ]year|first-? and second-?year|freshm[ae]n", text, re.I):
        out.append("first-year")
    if re.search(r"second[- ]year|sophomore", text, re.I):
        out.append("sophomore")
    if re.search(r"penultimate|\bjuniors?\b", text, re.I):
        out.append("junior")
    if re.search(r"\bph\.?d\b|doctoral|graduate students?", text, re.I):
        out.append("grad")
    return out or ["any"]


def janestreet():
    """Jane Street's current programs, with each session's dates and deadline."""
    page = http.get_text(JS_PAGE)
    cards = {}
    for href, body in _CARD.findall(page):
        title = re.search(r'class="program-title">(.*?)</h3>', body, re.S)
        desc = re.search(r'class="description">(.*?)</p>', body, re.S)
        if title:
            cards[_text(title.group(1))] = (href, _text(desc.group(1)) if desc else "")
    if not cards:
        raise http.FetchError("Jane Street programs page had no program cards")
    feed = {item.get("name"): item for item in http.get_json(JS_FEED) if isinstance(item, dict)}

    out = []
    for name, (href, desc) in sorted(cards.items()):
        sessions, rolling = [], False
        for s in (feed.get(name) or {}).get("sessions") or []:
            day = (s.get("deadline") or "")[:10]
            if not day:
                continue                      # a retired session: the feed keeps its form, not its dates
            if day >= "2090":
                rolling = True
                day = None
            offices = [_JS_OFFICE.get(o, o) for o in (s.get("office") or "").split("-") if o]
            sessions.append({"where": " / ".join(offices) or None,
                             "dates": _text(s.get("dates")) or None,
                             "deadline": day})
        sessions.sort(key=lambda s: (s["deadline"] or "9999", s["where"] or ""))
        research = any(word in name.lower() for word in _JS_RESEARCH)
        url = "https://www.janestreet.com" + href
        out.append({
            "id": "jane-street-" + href.rstrip("/").rsplit("/", 1)[-1],
            "name": name,
            "org": "Jane Street",
            "track": "research" if research else "insight",
            "type": "Research program" if research else "Insight program",
            "fields": ["quant", "software"],
            "topics": [],
            "years": years_from(desc),
            "summary": desc,
            "url": url,
            "apply_url": url,
            "rolling": rolling,
            "sessions": sessions,
            "live": True,
        })
    return out


def _older(today, since, days):
    """True when `since` is more than `days` before `today`, or was never recorded."""
    if not since:
        return True
    return (date.fromisoformat(today) - date.fromisoformat(since)).days > days


def status(program, today):
    """One of STATUSES for an ISO date string `today`."""
    if program.get("live"):
        sessions = program.get("sessions") or []
        if any(s["deadline"] and s["deadline"] >= today for s in sessions):
            return "open"
        if program.get("rolling"):
            return "rolling"
        return "closed" if sessions else "tba"
    state = program.get("dates_status")
    deadline, opens, checked = program.get("deadline"), program.get("opens"), program.get("verified_at")
    if state == "closed_for_cycle":
        return "unconfirmed" if _older(today, checked, TRUST_DAYS_LONG) else "closed"
    if state == "not_yet_announced":
        return "unconfirmed" if _older(today, checked, TRUST_DAYS) else "tba"
    if deadline:
        if today > deadline:
            return "unconfirmed" if _older(today, deadline, TRUST_DAYS_LONG) else "closed"
        return "upcoming" if opens and today < opens else "open"
    if state == "rolling" or program.get("rolling"):
        return "unconfirmed" if _older(today, checked, TRUST_DAYS_LONG) else "rolling"
    if opens and today < opens:
        return "upcoming"
    return "unconfirmed" if _older(today, max(checked or "", opens or "") or None, TRUST_DAYS) else "open"


_ORDER = {name: rank for rank, name in enumerate(STATUSES)}


def prepare(programs, today):
    """Programs as the site wants them: status worked out, soonest deadline first."""
    out = []
    for program in programs:
        row = {k: program[k] for k in SITE_KEYS if program.get(k) not in (None, "", [])}
        state = status(program, today)
        row["status"] = state
        if program.get("live"):
            live = [s for s in program.get("sessions") or [] if s["deadline"] is None or s["deadline"] >= today]
            row["sessions"] = live
            dated = [s["deadline"] for s in live if s["deadline"]]
            if dated:
                row["deadline"] = min(dated)
            row["location"] = ", ".join(sorted({s["where"] for s in live if s["where"]})) or None
            row["verified_at"] = program.get("verified_at") or today      # the day the feed was last read
            if not row["location"]:
                row.pop("location")
        out.append(row)
    out.sort(key=lambda r: (_ORDER[r["status"]], _when(r), r["org"].lower(), r["name"].lower()))
    return out


def _when(row):
    """The date that matters within a group: the deadline while open, the opening day before that."""
    if row["status"] == "open":
        return row.get("deadline") or "9999"
    if row["status"] == "upcoming":
        return row.get("opens") or "9999"
    return ""
