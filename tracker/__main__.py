"""python -m tracker <command>

    update [--force] [--dist DIR]   the daily run: read every board, update data/, write the site
    build  [--dist DIR]             write the site from the committed data, without the network
    check  <ats> <slug>             read one board and show what would be kept (before adding it)
    probe                           check boards and live programs without saving them
    discover [listings.json]        list possible missing boards without adding them
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter
from datetime import date

from . import build, discover, http, programs, sources

ROOT = build.ROOT


def _summary(text):
    print(text)
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def _option(args, name, default):
    if name in args:
        i = args.index(name)
        if i + 1 < len(args):
            return args[i + 1]
    return default


def probe():
    """Use the same readers and filters as update, without merging yesterday's results."""
    results = build.fetch(build.read_json("companies.json", []))
    lines = ["## Source probe", "", "| Company | Board | Postings | Kept | Coverage | Seconds | Problem |",
             "|---|---|---:|---:|---|---:|---|"]
    errors = 0
    for r in results:
        board = r["board"]
        key = sources.board_key(board)
        kept = build.keep(r, key, date.today(), Counter())
        problem = r["error"] or r.get("warning") or ""
        errors += bool(problem)
        status = "failed" if r["error"] else "incomplete" if problem else "full" if r["complete"] else "search"
        lines.append("| %s | `%s` | %d | %d | %s | %.1f | %s |" % (
            board["name"], key, len(r["postings"]), len(kept), status, r["seconds"], problem.replace("|", "/")))
    lines += ["", "%d boards checked, %d with errors." % (len(results), errors)]
    try:
        live = programs.janestreet()
        lines += ["", "Jane Street returned %d programs and %d sessions." % (
            len(live), sum(len(p["sessions"]) for p in live))]
    except Exception as exc:
        lines += ["", "Jane Street program check failed (%s)." % exc]
        errors += 1
    _summary("\n".join(lines))
    print(http.stats())
    return int(bool(errors) or not results)


def find_boards(path=None):
    try:
        if path:
            with open(path, encoding="utf-8") as fh:
                listings = json.load(fh)
        else:
            listings = http.get_json(discover.LISTINGS)
        candidates = discover.candidates(listings, build.read_json("companies.json", []))
    except (OSError, ValueError, http.FetchError) as exc:
        print("Could not compare listings (%s)" % exc)
        return 1
    print("%d possible boards. Verify each employer and its postings before adding it." % len(candidates))
    for board in candidates:
        print("%4d  %-32s %s" % (len(board["urls"]), board["name"], build.board_url(board)))
    return 0


def check(ats, slug, *extra):
    """Read one board and show what the classifier would keep."""
    if ats not in sources.READERS:
        print("Unknown source %r. Known: %s" % (ats, ", ".join(sorted(sources.READERS))))
        return 64
    boards = build.read_json("companies.json", [])
    board = next((b for b in boards if b["ats"] == ats and b["slug"] == slug),
                 {"name": slug, "ats": ats, "slug": slug, "sectors": ["software"]})
    if "--eu" in extra and ats == "lever":
        board["eu"] = True
    sectors = [arg for arg in extra if arg != "--eu"]
    if sectors:
        board["sectors"] = sectors
    if ats == "eightfold" and not board.get("host"):
        print("Eightfold requires host and domain in companies.json.")
        return 64
    result = build.fetch([board])[0]
    key = sources.board_key(board)
    if result["error"]:
        print("%s could not be read: %s" % (key, result["error"]))
        return 1
    kept = build.keep(result, key, date.today(), Counter())
    print("%s  %d postings (%s), %d student roles" % (
        key, len(result["postings"]), "complete" if result["complete"] else "partial", len(kept)))
    if result.get("warning"):
        print(result["warning"])
    for r in list(kept.values())[:40]:
        print("  %-10s %-22s %-18s %s" % (r["kind"], ",".join(r["fields"]), ",".join(r["terms"]), r["title"][:80]))
    print(json.dumps(board))
    return 0


def main(argv):
    command = argv[0] if argv else ""
    dist = _option(argv, "--dist", os.path.join(ROOT, "dist"))
    if command == "update":
        try:
            _summary(build.update(dist, force="--force" in argv))
        except build.Refused as exc:
            _summary("## Not published\n\n%s" % exc)
            return 2
        return 0
    if command == "build":
        print(build.rebuild(dist))
        return 0
    if command == "check" and len(argv) >= 3:
        return check(*argv[1:])
    if command == "discover" and len(argv) <= 2:
        return find_boards(*argv[1:])
    if command == "probe":
        return probe()
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
