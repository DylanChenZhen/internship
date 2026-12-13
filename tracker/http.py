"""The only place that talks to the network.

Standard library only: gzip, a couple of retries with backoff, and a cap on
how many requests run against any one host at a time (every Greenhouse board
is the same host, so a global cap alone would still let us lean on it).
"""

from __future__ import annotations

import gzip
import http.client
import json
import random
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from email.utils import parsedate_to_datetime

# Generic on purpose: nothing here identifies the person running the tracker.
UA = "Mozilla/5.0 (compatible; student-opportunity-tracker/1.0)"
# A few career sites only answer something that looks like a browser.
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

RETRYABLE = {429, 500, 502, 503, 504}
PER_HOST = 6

_sems: dict = {}
_guard = threading.Lock()
_stats = {"requests": 0, "bytes": 0, "retries": 0}


class FetchError(Exception):
    """A request that did not produce a usable response."""

    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


def stats() -> dict:
    with _guard:
        return dict(_stats)


def _host_sem(url: str) -> threading.BoundedSemaphore:
    host = urllib.parse.urlsplit(url).netloc.lower()
    with _guard:
        sem = _sems.get(host)
        if sem is None:
            sem = _sems[host] = threading.BoundedSemaphore(PER_HOST)
        return sem


def _decode(raw: bytes, encoding: str) -> bytes:
    encoding = (encoding or "").lower()
    if "gzip" in encoding:
        return gzip.decompress(raw)
    if "deflate" in encoding:
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(raw, -zlib.MAX_WBITS)
    return raw


def _retry_after(headers):
    """Retry-After can be a delay in seconds or an HTTP date."""
    value = (headers or {}).get("Retry-After")
    if not value:
        return 0
    try:
        return int(value)
    except ValueError:
        try:
            return parsedate_to_datetime(value).timestamp() - time.time()
        except (ValueError, TypeError, OverflowError):
            return 0


def request(url, data=None, headers=None, timeout=25, retries=2, browser=False):
    """GET (or POST when `data` is given) and return the body as bytes."""
    hdrs = {
        "User-Agent": BROWSER_UA if browser else UA,
        "Accept": "application/json, text/html;q=0.9, */*;q=0.5",
        "Accept-Encoding": "gzip",
        "Accept-Language": "en-US,en;q=0.8",
    }
    if headers:
        hdrs.update(headers)
    body = None
    if data is not None:
        body = data if isinstance(data, bytes) else json.dumps(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")

    sem = _host_sem(url)
    last = None
    delay = 0
    for attempt in range(retries + 1):
        if attempt:
            with _guard:
                _stats["retries"] += 1
            time.sleep(max(delay, min(2 ** attempt + random.random(), 12)))
            delay = 0
        req = urllib.request.Request(url, data=body, headers=hdrs)
        try:
            with sem:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                    out = _decode(raw, resp.headers.get("Content-Encoding", ""))
            with _guard:
                _stats["requests"] += 1
                _stats["bytes"] += len(raw)
            return out
        except urllib.error.HTTPError as exc:
            if exc.fp is not None:
                exc.close()
            with _guard:
                _stats["requests"] += 1
            last = FetchError("HTTP %s" % exc.code, exc.code)
            if exc.code not in RETRYABLE:
                break
            delay = _retry_after(exc.headers)
            if delay > 60:
                break  # leave longer waits for the next run
            if exc.code == 429 and delay <= 0:
                delay = 10 * (attempt + 1)
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError, EOFError, zlib.error) as exc:
            reason = getattr(exc, "reason", exc)
            last = FetchError("%s: %s" % (type(exc).__name__, str(reason)[:120]))
    raise last or FetchError("request failed")


def get_json(url, **kw):
    raw = request(url, **kw)
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise FetchError("not JSON (%d bytes)" % len(raw))


def post_json(url, payload, **kw):
    return get_json(url, data=payload, **kw)


def get_text(url, **kw) -> str:
    return request(url, **kw).decode("utf-8", "replace")
