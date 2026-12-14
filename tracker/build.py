"""The daily run: read every board, keep the student roles, remember what was seen, write the site.

State lives in three small files under data/, each written one record per line
so a day's commit is a short diff of what actually changed:

    roles.json    every open student role, with the day it was first seen
    boards.json   boards read at least once, and any that are failing now
    history.csv   one line of totals per day

A role is only ever dropped on evidence. If a board cannot be read today its
roles are carried forward untouched, a board that suddenly lists nothing is
believed only when it still lists nothing the next day, and a board that can
only be searched (not listed in full) gets a few days' grace before an unseen
role is let go. A run that looks wrong as a whole is refused: nothing is
written and yesterday's site stays up.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone

from . import classify, http, programs, sources

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SITE = os.path.join(ROOT, "site")

WORKERS = 16
FAIL_DAYS = 7        # days an unreadable board's last known roles are carried
PARTIAL_DAYS = 4     # days a role may go unseen on a board that cannot be listed in full
COLLAPSE = 0.6       # refuse to publish when open roles fall below this share of the last run
MAX_AGE = 14         # days an internship or new-grad posting stays in the main list, unless it is open all year
LEFT_OUT = {"product"}   # fields the site does not show: a role with only these is left off, the rest lose the label
KEPT_OPEN = 365      # a posting up longer than this is a requisition its employer keeps open, or reuses
REGION_ORDER = ("us", "canada", "europe", "asia", "other")

BOARD_URL = {
    "greenhouse": "https://job-boards.greenhouse.io/%s",
    "lever": "https://jobs.lever.co/%s",
    "ashby": "https://jobs.ashbyhq.com/%s",
    "smartrecruiters": "https://jobs.smartrecruiters.com/%s",
    "workable": "https://apply.workable.com/%s/",
    "recruitee": "https://%s.recruitee.com/",
    "rippling": "https://ats.rippling.com/%s/jobs",
    "gem": "https://jobs.gem.com/%s",
    "pinpoint": "https://%s.pinpointhq.com/",
}
BOARD_URL_FIXED = {
    "janestreet": "https://www.janestreet.com/join-jane-street/open-roles/",
    "amazon": "https://www.amazon.jobs/en/teams/internships-for-students",
}


class Refused(Exception):
    """Today's run looks wrong as a whole; nothing is written."""


# ------------------------------------------------------------------ files

def read_json(name, default):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_rows(name, rows):
    """A JSON array with one record per line: diffs show exactly what changed."""
    path = os.path.join(DATA, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("[\n" + ",\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows) + "\n]\n")


def board_url(board):
    ats = board["ats"]
    if ats in BOARD_URL_FIXED:
        return BOARD_URL_FIXED[ats]
    if ats == "eightfold":
        return "https://%s/careers" % board["host"]
    if ats == "lever" and board.get("eu"):
        return "https://jobs.eu.lever.co/%s" % board["slug"]
    return BOARD_URL[ats] % board["slug"]


def _days(later, earlier):
    return (date.fromisoformat(later) - date.fromisoformat(earlier)).days


# ------------------------------------------------------------------ fetch

def fetch(boards):
    """Read every board. One bad board never stops the run."""
    def one(board):
        started = time.time()
        warnings = []
        try:
            postings, complete = sources.read(board, warn=warnings.append)
            return {"board": board, "postings": postings, "complete": complete, "error": None,
                    "warning": ", ".join(warnings), "seconds": time.time() - started}
        except Exception as exc:  # noqa: BLE001
            return {"board": board, "postings": [], "complete": False,
                    "error": "%s: %s" % (type(exc).__name__, str(exc)[:160]), "seconds": time.time() - started}

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        return list(pool.map(one, boards))


# ------------------------------------------------------------------ merge

def _home_region(postings):
    """Where a board's jobs mostly are; used for a role whose location says nothing."""
    seen = Counter()
    for p in postings:
        found, _ = classify.regions(p.get("location") or "")
        for region in found:
            seen[region] += 1
    if not seen:
        return None
    region, n = seen.most_common(1)[0]
    return region if n >= 0.7 * sum(seen.values()) else None


def rules_version():
    """Changes whenever the classifier does, so that a change of rules is never reported as news."""
    with open(classify.__file__, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()[:12]


def keep(result, key, day, reasons):
    """The student roles among one board's postings, by id."""
    board = result["board"]
    sectors = board.get("sectors") or []
    kept, home = {}, None
    for posting in result["postings"]:
        record, why = classify.classify(posting, sectors, day)
        if record is None:
            reasons[why] += 1
            continue
        first = kept.get(record["id"])
        if first:                                  # the same role listed once per location
            if record["location"] and record["location"] not in first["location"].split("; "):
                first["location"] = "; ".join(x for x in (first["location"], record["location"]) if x)
            first["regions"] = sorted(set(first["regions"]) | set(record["regions"]), key=REGION_ORDER.index)
            if record.get("remote"):
                first["remote"] = True
            continue
        record["board"] = key
        record["company"] = board["name"]
        kept[record["id"]] = record
    for record in kept.values():
        if not record["regions"]:
            if home is None:
                home = _home_region(result["postings"]) or ""
            if home:
                record["regions"] = [home]
    return kept


def merge(results, previous, state, today, rules=None):
    """Fold today's postings into yesterday's roles. Returns (roles, state, report)."""
    day = date.fromisoformat(today)
    before = {}
    for role in previous:
        before.setdefault(role["board"], {})[role["id"]] = role
    known = set(state.get("known") or [])
    failing = dict(state.get("failing") or {})
    same_rules = rules is None or state.get("rules") == rules
    roles, reasons = {}, Counter()
    partial = {}
    report = {"failed": [], "warnings": [], "postings": 0, "carried": 0, "unread": 0}

    for result in results:
        board = result["board"]
        key = sources.board_key(board)
        old = before.get(key, {})
        report["postings"] += len(result["postings"])
        kept = {} if result["error"] else keep(result, key, day, reasons)

        problem = result["error"]
        if not problem and result["complete"] and old and not kept and (len(old) >= 5 or not result["postings"]):
            problem = "listed no student roles (had %d)" % len(old)
        if problem:
            entry = dict(failing.get(key) or {})
            # A network failure is not a prior confirmation of an empty board.
            empty = not result["error"]
            if not entry or bool(entry.get("empty")) != empty:
                entry = {"since": today, "runs": 0}
                if empty:
                    entry["empty"] = True
            entry["runs"] += 1
            entry["error"] = problem
            waited = _days(today, entry["since"])
            # An unreadable board keeps its roles for a week; an empty one is believed the next day.
            carry = waited <= FAIL_DAYS if result["error"] else waited < 1
            if carry or result["error"]:
                failing[key] = entry
                report["failed"].append((board["name"], key, problem, entry["runs"]))
                report["unread"] += 1 if result["error"] else 0
                if carry:
                    roles.update(old)
                    report["carried"] += len(old)
                continue
        failing.pop(key, None)

        news = key in known and same_rules and not (state.get("partial") or {}).get(key)
        for rid, record in kept.items():
            was = old.get(rid)
            record["first_seen"] = was.get("first_seen") if was else (today if news else None)
            roles[rid] = record
        if not result["complete"]:
            warning = result.get("warning") or ""
            partial[key] = warning
            if warning:
                report["warnings"].append((board["name"], key, warning))
            for rid, role in old.items():
                if rid in roles:
                    continue
                missed = role.get("missed") or today
                if _days(today, missed) <= (FAIL_DAYS if warning else PARTIAL_DAYS):
                    roles[rid] = dict(role, missed=missed)
        known.add(key)

    # A board removed from the registry takes its roles with it.
    live = {sources.board_key(r["board"]) for r in results}
    out = sorted(roles.values(), key=lambda r: r["id"])
    previous_ids = {r["id"] for r in previous}
    report.update({
        "reasons": reasons,
        "added": sum(1 for r in out if r["id"] not in previous_ids),
        "removed": len(previous_ids - set(roles)),
        "boards": len(results),
        "partial": len(partial),
    })
    new_state = {"known": sorted(known & live), "failing": {k: v for k, v in failing.items() if k in live},
                 "partial": partial}
    if rules:
        new_state["rules"] = rules
    return out, new_state, report


# ------------------------------------------------------------------- site

def on_site(role, today):
    """Whether the site shows a role today: False, True, or "all-year" for a posting kept past MAX_AGE
    only because it is open all year, which the site lists under a filter of its own."""
    return _site_state(role, today)


def _site_state(role, today):
    """Competitive roles fill fast, so an internship or new-grad
    posting leaves the site MAX_AGE days after its posting date, unless it is open all year: it says
    so, or it has been up for more than a year without naming a term that has come round. Palantir's
    "Software Engineer, Internship", posted in 2021, stays; Affirm's "Software Engineer Intern (Summer
    2027)", posted on 2 October 2026, goes in mid-October. Fellowships and programs run to deadlines of
    their own, and a posting with no date cannot be aged, so those stay. Nothing is dropped from
    roles.json: the tracker keeps following every open posting."""
    if role.get("kind") not in ("intern", "newgrad") or not role.get("posted"):
        return True
    try:
        age = _days(today, role["posted"][:10])
    except ValueError:
        return True
    terms = role.get("terms") or []
    if age <= MAX_AGE:
        return True
    if classify.year_round(role.get("title"), terms):
        return "all-year"
    if age > KEPT_OPEN:
        # A requisition reused for "2027" counts until 2027 arrives; one for a year now under way is done.
        years = [int(t.split()[-1]) for t in terms if t.split()[-1].isdigit()]
        return "all-year" if not years or max(years) > int(today[:4]) else False
    return False


def shown_fields(role):
    """The fields the site shows for a role; empty when every one of them is left out."""
    return [f for f in role.get("fields") or [] if f not in LEFT_OUT]


def site_roles(roles, today=None):
    """One row per company and title; a role open in four cities is one row with four links. A row
    is marked "a" when every posting in it is up past MAX_AGE and kept only because it is open all year."""
    grouped = {}
    for role in roles:
        key = (role["company"], role["title"].lower(), role["kind"])
        row = grouped.get(key)
        if row is None:
            row = grouped[key] = {
                "c": role["company"], "t": role["title"], "k": role["kind"], "f": [],
                "m": [], "r": [], "l": [], "p": None, "n": None,
            }
        row["l"].append([role["location"], role["url"]])
        if today:
            row["_fresh"] = row.get("_fresh") or on_site(role, today) is True
        for field in shown_fields(role):
            if field not in row["f"]:
                row["f"].append(field)
        for term in role.get("terms") or []:
            if term not in row["m"]:
                row["m"].append(term)
        for region in role.get("regions") or []:
            if region not in row["r"]:
                row["r"].append(region)
        for src, dst in (("posted", "p"), ("first_seen", "n")):
            if role.get(src) and (row[dst] is None or role[src] > row[dst]):
                row[dst] = role[src]
        for src, dst in (("degree", "g"), ("years", "y")):
            for value in role.get(src) or []:
                row.setdefault(dst, [])
                if value not in row[dst]:
                    row[dst].append(value)
        if role.get("coop"):
            row["o"] = 1
        if role.get("remote"):
            row["w"] = 1
        if role.get("pay") and "$" not in row:
            row["$"] = role["pay"]
    rows = list(grouped.values())
    for row in rows:
        row["l"].sort()
        if today and not row.pop("_fresh", False):
            row["a"] = 1
        for key in ("p", "n"):
            if row[key] is None:
                del row[key]
    rows.sort(key=lambda r: (r["c"].lower(), r["t"].lower()))
    rows.sort(key=lambda r: max(r.get("n") or "", r.get("p") or ""), reverse=True)     # newest first
    return rows


def write_site(roles, boards, state, today, dist, stamp=None):
    """Copy the static shell and write the one data file it reads."""
    if os.path.isdir(dist):
        shutil.rmtree(dist)
    shutil.copytree(SITE, dist)

    listing = list(read_json("programs.json", []))
    live = read_json("live.json", {})
    listing += [dict(entry, verified_at=live.get("checked")) for entry in live.get("janestreet") or []]
    current = [role for role in roles if on_site(role, today)]
    shown = [role for role in current if shown_fields(role) or not role.get("fields")]
    rows = site_roles(shown, today)
    open_at = Counter(row["c"] for row in rows)
    companies = {}
    known = set(state.get("known") or [])
    failing = state.get("failing") or {}
    partial = state.get("partial") or {}
    coverage = Counter()
    for board in boards:
        name, key, url = board["name"], sources.board_key(board), board_url(board)
        entry = companies.setdefault(name, {"s": board.get("sectors") or [], "n": open_at[name]})
        if "u" not in entry:
            entry["u"] = url
        else:
            entry.setdefault("more", []).append(url)
        if key in failing:
            status = "empty" if failing[key].get("empty") else "failed"
        elif key not in known:
            status = "pending"
        elif key in partial:
            status = "incomplete" if partial[key] else "search"
        else:
            continue
        coverage[status] += 1
        entry.setdefault("status", {})[len(entry.get("more", []))] = status
    data = {
        "generated": stamp or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "checked": state.get("checked"),
        "today": today,
        "stats": {
            "roles": len(rows), "postings": len(shown), "aged": len(roles) - len(current),
            "left_out": len(current) - len(shown), "all_year": sum(1 for row in rows if row.get("a")),
            "companies": len(companies),
            "hiring": sum(1 for c in companies.values() if c["n"]), "boards": len(boards),
            "failing": coverage["failed"] + coverage["empty"], "coverage": coverage,
        },
        "roles": rows,
        "programs": programs.prepare(listing, today),
        "companies": companies,
        "direct": read_json("direct.json", []),
    }
    with open(os.path.join(dist, "data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, separators=(",", ":"))
    return data


# -------------------------------------------------------------------- run

def refresh_programs(today):
    """Read Jane Street's program feed; keep yesterday's copy if it cannot be read."""
    previous = read_json("live.json", {})
    try:
        found = programs.janestreet(today)
        if not found or len(found) < COLLAPSE * len(previous.get("janestreet") or []):
            raise http.FetchError("only %d programs returned" % len(found))
    except Exception as exc:  # noqa: BLE001
        return "Jane Street programs not refreshed (%s); showing the copy read on %s" % (
            str(exc)[:120], previous.get("checked", "no earlier day"))
    with open(os.path.join(DATA, "live.json"), "w", encoding="utf-8") as fh:
        json.dump({"checked": today, "janestreet": found}, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    return None


def record_history(today, roles, report, seconds):
    path = os.path.join(DATA, "history.csv")
    header = ["date", "open", "added", "removed", "boards", "failing", "requests", "seconds"]
    rows, added, removed = [], report["added"], report["removed"]
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as fh:
            for row in csv.reader(fh):
                if not row or row[0] == "date":
                    continue
                if row[0] != today:
                    rows.append(row)
                    continue
                try:                                 # an earlier run today: the day's changes add up
                    added, removed = added + int(row[2]), removed + int(row[3])
                except (IndexError, ValueError):
                    pass
    traffic = http.stats()
    rows.append([today, len(roles), added, removed, report["boards"],
                 len(report["failed"]), traffic["requests"], int(seconds)])
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def summary(today, roles, data, report, note, seconds):
    traffic = http.stats()
    lines = [
        "## Opportunities · %s" % today, "",
        "**%d** open student roles on the site (%d postings) at %d of %d companies · **+%d** new, **−%d** gone" % (
            data["stats"]["roles"], data["stats"]["postings"], data["stats"]["hiring"], data["stats"]["companies"],
            report["added"], report["removed"]),
        "",
        "%d more postings are open but not shown: internships and new-grad roles up more than %d days that "
        "are not open all year (%d open postings in all). %d product and design postings are left out, and "
        "%d rows open all year are listed under their own filter." % (
            data["stats"]["aged"], MAX_AGE, len(roles), data["stats"]["left_out"], data["stats"]["all_year"]),
        "",
        "%d of %d boards reached (%d partial) in %.0f s · %d requests · %.1f MB · %d postings examined · %d programs listed" % (
            report["boards"] - report["unread"], report["boards"], report["partial"],
            seconds, traffic["requests"], traffic["bytes"] / 1e6, report["postings"],
            len(data["programs"])),
        "",
        "Kept by kind: " + ", ".join("%s %d" % kv for kv in Counter(r["kind"] for r in roles).most_common()),
        "",
        "Set aside: " + (", ".join("%s %d" % kv for kv in report["reasons"].most_common()) or "nothing"),
    ]
    if note:
        lines += ["", "> " + note]
    if report["warnings"]:
        lines += ["", "### Incomplete responses", ""]
        lines += ["- %s (`%s`) — %s" % (name, key, message) for name, key, message in report["warnings"]]
    if report["failed"]:
        lines += ["", "### Failed or unexpectedly empty boards (%d)" % len(report["failed"]), "",
                  "| Company | Board | Runs failing | Error |", "|---|---|---:|---|"]
        lines += ["| %s | `%s` | %d | %s |" % (name, key, runs, error.replace("|", "/"))
                  for name, key, error, runs in report["failed"]]
        lines += ["", "Their last known roles are carried for up to %d days (%d roles today)." % (
            FAIL_DAYS, report["carried"])]
    return "\n".join(lines) + "\n"


def update(dist, force=False, today=None):
    """The whole daily run. Returns the Markdown summary."""
    started = time.time()
    today = today or datetime.now(timezone.utc).date().isoformat()
    boards = read_json("companies.json", [])
    if not boards:
        raise Refused("The board registry is missing or empty.")
    previous = read_json("roles.json", [])
    state = read_json("boards.json", {})

    results = fetch(boards)
    roles, state, report = merge(results, previous, state, today, rules_version())
    if not force:
        if report["unread"] > len(boards) / 2:
            raise Refused("%d of %d boards could not be read: not publishing." % (report["unread"], len(boards)))
        if len(previous) >= 200 and len(roles) < COLLAPSE * len(previous):
            raise Refused("%d roles today against %d last run: not publishing. Re-run with --force if this is real."
                          % (len(roles), len(previous)))

    note = refresh_programs(today)
    state["checked"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_rows("roles.json", roles)
    with open(os.path.join(DATA, "boards.json"), "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")
    seconds = time.time() - started
    record_history(today, roles, report, seconds)
    data = write_site(roles, boards, state, today, dist)
    return summary(today, roles, data, report, note, seconds)


def rebuild(dist, today=None):
    """Write the site from the committed state, without touching the network."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    boards = read_json("companies.json", [])
    data = write_site(read_json("roles.json", []), boards, read_json("boards.json", {}), today, dist)
    return "%d roles, %d programs written to %s" % (data["stats"]["roles"], len(data["programs"]), dist)
