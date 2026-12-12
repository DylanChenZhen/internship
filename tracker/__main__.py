"""python -m tracker <command>"""

from __future__ import annotations

import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from . import http, sources

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def probe():
    """Read every board once and say what came back. No files are written."""
    boards = json.load(open(os.path.join(ROOT, "data", "companies.json"), encoding="utf-8"))

    def one(board):
        t0 = time.time()
        try:
            postings, complete = sources.read(board)
            return board, len(postings), complete, None, time.time() - t0
        except Exception as exc:  # noqa: BLE001 - one bad board never stops the run
            return board, 0, False, "%s: %s" % (type(exc).__name__, exc), time.time() - t0

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(one, boards))
    lines = ["| Board | Source | Postings | Complete | Seconds | Error |", "|---|---|---:|---|---:|---|"]
    for board, n, complete, err, secs in results:
        lines.append("| %s | %s | %d | %s | %.1f | %s |" % (
            board["name"], board["ats"], n, "yes" if complete else "no", secs, err or ""))
    report = "\n".join(lines)
    print(report)
    print(http.stats())
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("## Source probe\n\n" + report + "\n")
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "probe"
    sys.exit({"probe": probe}[command]())
