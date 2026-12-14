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
from html.parser import HTMLParser
from urllib.parse import urljoin

from . import http

TRACKS = ("insight", "startup", "research", "community")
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
    if re.search(r"first[- ]year|first-? and second[- ]year|freshm[ae]n", text, re.I):
        out.append("first-year")
    if re.search(r"second[- ]year|sophomore", text, re.I):
        out.append("sophomore")
    if re.search(r"penultimate|\bjuniors?\b", text, re.I):
        out.append("junior")
    if re.search(r"\bseniors?\b|final[- ]year", text, re.I) and "hs" not in out:
        out.append("senior")
    if re.search(r"\bundergrads?\b|\bundergraduates?\b", text, re.I) and not set(out) & set(YEARS[1:5]):
        out.extend(YEARS[1:5])
    if re.search(r"\bph\.?d\b|doctoral|\bgraduate students?", text, re.I):
        out.append("grad")
    return out or ["any"]


class _Cards(HTMLParser):
    """Collect public program links without depending on attribute order or nested markup."""

    def __init__(self):
        super().__init__()
        self.cards = {}
        self.href = None
        self.card = None
        self.capture = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "a":
            self.href = urljoin(JS_PAGE, attrs.get("href") or "").split("?")[0].split("#")[0]
        if "program-card" in classes:
            if self.card is not None or not self.href or not self.href.startswith(JS_PAGE):
                raise http.FetchError("unexpected Jane Street program link")
            self.card = {"program-title": [], "description": []}
        if self.card is not None:
            for key in self.card:
                if key in classes:
                    self.capture = tag, key

    def handle_data(self, data):
        if self.capture:
            self.card[self.capture[1]].append(data)

    def handle_endtag(self, tag):
        if self.capture and tag == self.capture[0]:
            self.capture = None
        if tag != "a":
            return
        if self.card is not None:
            slug = self.href.rstrip("/").rsplit("/", 1)[-1]
            name, desc = (" ".join("".join(parts).split()) for parts in self.card.values())
            if not name or self.href == JS_PAGE or not re.fullmatch(r"[a-z0-9-]+", slug):
                raise http.FetchError("incomplete Jane Street program card")
            self.cards[slug] = (name, self.href, desc)
        self.href = self.card = self.capture = None


def _slug(name):
    return re.sub(r"[^a-z0-9]+", "-", _text(name).casefold()).strip("-")


def _sessions(feed):
    """Index sessions by normalized program name, merging duplicate feed rows."""
    if not isinstance(feed, list):
        raise http.FetchError("unexpected Jane Street program feed")
    by_name = {}
    for item in feed:
        if not isinstance(item, dict):
            continue
        name = _text(item.get("name"))
        if not name or not isinstance(item.get("sessions"), list):
            raise http.FetchError("malformed Jane Street program")
        for s in item["sessions"]:
            if not isinstance(s, dict):
                raise http.FetchError("malformed Jane Street session")
            day = (s.get("deadline") or "")[:10]
            if not day:
                continue  # the feed retains retired forms with no dates
            try:
                date.fromisoformat(day)
            except ValueError as exc:
                raise http.FetchError("invalid deadline for %s" % name) from exc
            office = s.get("office") or ""
            if s.get("designate_as_virtual") or office == "OFF-SITE":
                where = "Virtual"
            else:
                where = " / ".join(_JS_OFFICE.get(o, o) for o in office.split("-") if o)
            session = {"where": where or None, "dates": _text(s.get("dates")) or None,
                       "deadline": day if day < "2090" else None}
            _, sessions = by_name.setdefault(_slug(name), (name, []))
            if session not in sessions:
                sessions.append(session)
    if not by_name:
        raise http.FetchError("Jane Street feed had no dated sessions")
    return by_name


def janestreet(today=None):
    """Join the public cards to the session feed, retaining active feed-only programs."""
    today = today or date.today().isoformat()
    parser = _Cards()
    parser.feed(http.get_text(JS_PAGE))
    parser.close()
    cards = parser.cards
    if not cards or parser.card is not None:
        raise http.FetchError("Jane Street programs page had missing or incomplete cards")
    feed = _sessions(http.get_json(JS_FEED))
    # A newly announced session may appear in the feed first. Link to the
    # directory until there is an official page, never guess an application URL.
    listed = {_slug(name) for name, _, _ in cards.values()} | set(cards)
    for key, (name, sessions) in feed.items():
        if key and key not in listed and any(not s["deadline"] or s["deadline"] >= today for s in sessions):
            cards[key] = (name, JS_PAGE, "")

    out = []
    for slug, (name, url, desc) in sorted(cards.items(), key=lambda item: item[1][0]):
        _, sessions = feed.get(_slug(name)) or feed.get(slug) or (None, [])
        sessions.sort(key=lambda s: (s["deadline"] or "9999", s["where"] or ""))
        research = any(word in name.lower() for word in _JS_RESEARCH)
        out.append({
            "id": "jane-street-" + slug,
            "name": name,
            "org": "Jane Street",
            "track": "research" if research else "insight",
            "type": "Research program" if research else "Insight program",
            "fields": ["quant", "software"],
            "topics": [],
            "years": years_from(desc),
            "summary": desc,
            "url": url,
            "apply_url": url if url != JS_PAGE else None,
            "rolling": any(s["deadline"] is None for s in sessions),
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
