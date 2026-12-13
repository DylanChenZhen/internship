"""python -m tracker <command>

    update [--force] [--dist DIR]   the daily run: read every board, update data/, write the site
    build  [--dist DIR]             write the site from the committed data, without the network
    check  <ats> <slug>             read one board and show what would be kept (before adding it)
    probe                           read every board once and report; writes nothing
"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from . import build, classify, http, sources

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
    """Read every board once and say what came back. No files are written."""
    boards = build.read_json("companies.json", [])

    def one(board):
        t0 = time.time()
        try:
            postings, complete = sources.read(board)
            return board, len(postings), complete, None, time.time() - t0
        except Exception as exc:  # noqa: BLE001 - one bad board never stops the run
            return board, 0, False, "%s: %s" % (type(exc).__name__, exc), time.time() - t0

    with ThreadPoolExecutor(max_workers=build.WORKERS) as pool:
        results = list(pool.map(one, boards))
    lines = ["## Source probe", "", "| Board | Source | Postings | Complete | Seconds | Error |",
             "|---|---|---:|---|---:|---|"]
    for board, n, complete, err, secs in results:
        lines.append("| %s | %s | %d | %s | %.1f | %s |" % (
            board["name"], board["ats"], n, "yes" if complete else "no", secs, err or ""))
    _summary("\n".join(lines))
    print(http.stats())
    return 1 if all(r[3] for r in results) else 0


def check(ats, slug, *extra):
    """Read one board and show what the classifier would keep."""
    board = {"name": slug, "ats": ats, "slug": slug, "sectors": list(extra)}
    if ats not in sources.READERS:
        print("Unknown source %r. Known: %s" % (ats, ", ".join(sorted(sources.READERS))))
        return 64
    try:
        postings, complete = sources.read(board)
    except http.FetchError as exc:
        print("%s:%s could not be read: %s" % (ats, slug, exc))
        return 1
    kept = []
    for posting in postings:
        record, _ = classify.classify(posting, board["sectors"], date.today())
        if record:
            kept.append(record)
    print("%s:%s  %d postings (%s), %d student roles" % (
        ats, slug, len(postings), "complete" if complete else "partial", len(kept)))
    for r in kept[:40]:
        print("  %-10s %-22s %-18s %s" % (r["kind"], ",".join(r["fields"]), ",".join(r["terms"]), r["title"][:80]))
    print(json.dumps({"name": slug, "ats": ats, "slug": slug, "sectors": board["sectors"] or ["software"]}))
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
    if command == "probe":
        return probe()
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
