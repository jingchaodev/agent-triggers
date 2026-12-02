"""Polite HTTP GET for Sources that live on the web (feeds, JSON lists, pages).

What "polite" means here, all enforced and all testable with a mocked transport:
  - a User-Agent that names this project and where to read about it
  - robots.txt is fetched, cached (TTL) and obeyed, including Crawl-delay; an unreachable robots.txt
    (5xx / network) defers the request instead of assuming permission
  - a minimum interval per HOST (default floor, a Trigger's `polite.min_interval`, or Crawl-delay: the largest wins),
    remembered across runs in SQLite; short waits sleep, long ones raise PoliteDeferral for the scheduler
  - conditional requests (ETag / If-Modified-Since); a 304 returns the cached body
  - timeouts, a body size cap, http/https only
  - errors: 5xx and network failures retry with exponential backoff and jitter; 429/503 Retry-After is honoured
    (a long one blocks the host across calls); other 4xx are not retried

Redirects are followed by the default transport; robots.txt is checked for the URL requested, not for the redirect target.
"""
from __future__ import annotations
import gzip
import random
import sqlite3
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlsplit

USER_AGENT_TOKEN = "agent-triggers"
DEFAULT_USER_AGENT = "agent-triggers/0.3 (+https://github.com/jingchaodev/agent-triggers; polite poller, honours robots.txt)"


class FetchError(Exception):
    """A fetch failed in a way the caller should report."""


class TransportError(FetchError):
    """The connection failed or timed out."""


class RobotsDisallowed(FetchError):
    pass


class TooLarge(FetchError):
    pass


class PoliteDeferral(FetchError):
    """Not an error: try again after `retry_after` seconds."""

    def __init__(self, message: str, retry_after: float):
        super().__init__(message)
        self.retry_after = retry_after


class HttpStatusError(FetchError):
    def __init__(self, status: int, url: str, retry_after: float | None = None):
        super().__init__(f"HTTP {status} for {url}")
        self.status, self.retry_after = status, retry_after


@dataclass
class Response:
    status: int
    headers: dict  # lower-case keys
    body: bytes


@dataclass
class FetchResult:
    status: int
    body: bytes
    headers: dict = field(default_factory=dict)
    from_cache: bool = False

    @property
    def text(self) -> str:
        charset = "utf-8"
        ctype = self.headers.get("content-type", "")
        if "charset=" in ctype:
            charset = ctype.split("charset=", 1)[1].split(";")[0].strip().strip('"') or "utf-8"
        try:
            return self.body.decode(charset, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")


SCHEMA = """
CREATE TABLE IF NOT EXISTS http_cache(url TEXT PRIMARY KEY, etag TEXT, last_modified TEXT, body BLOB, headers TEXT, fetched_at REAL);
CREATE TABLE IF NOT EXISTS http_hosts(host TEXT PRIMARY KEY, last_request REAL, blocked_until REAL);
CREATE TABLE IF NOT EXISTS http_robots(host TEXT PRIMARY KEY, fetched_at REAL, status INTEGER, text TEXT);
"""


class HttpState:
    """SQLite-backed memory: validators and bodies, per-host spacing and blocks, robots.txt."""

    def __init__(self, path):
        self._path = Path(path)
        with self._c() as c:
            c.executescript(SCHEMA)

    def _c(self):
        c = sqlite3.connect(self._path)
        c.row_factory = sqlite3.Row
        return c

    def cache_get(self, url):
        with self._c() as c:
            r = c.execute("SELECT * FROM http_cache WHERE url=?", (url,)).fetchone()
        return dict(r) if r else None

    def cache_put(self, url, etag, last_modified, body, headers, now):
        import json
        with self._c() as c:
            c.execute("INSERT OR REPLACE INTO http_cache VALUES(?,?,?,?,?,?)", (url, etag, last_modified, body, json.dumps(headers), now))

    def host(self, host):
        with self._c() as c:
            r = c.execute("SELECT * FROM http_hosts WHERE host=?", (host,)).fetchone()
        return (r["last_request"], r["blocked_until"]) if r else (None, None)

    def host_set(self, host, last_request=None, blocked_until=None):
        last, blocked = self.host(host)
        with self._c() as c:
            c.execute("INSERT OR REPLACE INTO http_hosts VALUES(?,?,?)",
                      (host, last_request if last_request is not None else last, blocked_until if blocked_until is not None else blocked))

    def robots_get(self, host):
        with self._c() as c:
            r = c.execute("SELECT * FROM http_robots WHERE host=?", (host,)).fetchone()
        return dict(r) if r else None

    def robots_put(self, host, status, text, now):
        with self._c() as c:
            c.execute("INSERT OR REPLACE INTO http_robots VALUES(?,?,?,?)", (host, now, status, text))


class UrllibTransport:
    """The real transport: urllib, gzip, timeout, bounded read. HTTP error statuses are returned, not raised."""

    def __init__(self, max_bytes: int):
        self._max = max_bytes

    def __call__(self, method, url, headers, timeout, body=None):
        req = urllib.request.Request(url, method=method, data=body, headers={**headers, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return self._read(resp.status, resp.headers, resp)
        except urllib.error.HTTPError as err:
            return self._read(err.code, err.headers, err)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise TransportError(f"{type(exc).__name__}: {exc}") from exc

    def _read(self, status, headers, fh):
        body = fh.read(self._max + 1)
        hdrs = {k.lower(): v for k, v in headers.items()}
        if hdrs.get("content-encoding") == "gzip" and body:
            try:
                body = gzip.GzipFile(fileobj=__import__("io").BytesIO(body)).read(self._max + 1)
            except (OSError, EOFError) as exc:
                raise TransportError(f"bad gzip body: {exc}") from exc
        return Response(status, hdrs, body)


def _retry_after(headers: dict, now: float) -> float | None:
    raw = headers.get("retry-after")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        try:
            return max(0.0, parsedate_to_datetime(raw).timestamp() - now)
        except (TypeError, ValueError):
            return None


class PoliteFetcher:
    def __init__(self, state: HttpState, transport=None, user_agent: str = DEFAULT_USER_AGENT, clock=time.time, sleep=time.sleep,
                 rng=None, default_min_interval: float = 10.0, max_wait: float = 30.0, timeout: float = 20.0,
                 max_bytes: int = 8_000_000, retries: int = 2, backoff_base: float = 1.0, robots_ttl: float = 86400.0):
        self.state, self._ua = state, user_agent
        self._transport = transport or UrllibTransport(max_bytes)
        self._clock, self._sleep, self._rng = clock, sleep, rng or random.Random()
        self._floor, self._max_wait, self._timeout = default_min_interval, max_wait, timeout
        self._max_bytes, self._retries, self._backoff, self._robots_ttl = max_bytes, retries, backoff_base, robots_ttl

    # ------------------------------------------------------------------ public
    def get_text(self, url: str, min_interval: float | None = None) -> str:
        return self.get(url, min_interval).text

    def get(self, url: str, min_interval: float | None = None) -> FetchResult:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise FetchError(f"only http and https URLs are fetched, got {url!r}")
        host = parts.netloc.lower()
        now = self._clock()
        _, blocked = self.state.host(host)
        if blocked and blocked > now:
            raise PoliteDeferral(f"{host} asked us to back off", blocked - now)
        robots = self._robots(parts.scheme, host)
        if not robots.can_fetch(USER_AGENT_TOKEN, url):
            raise RobotsDisallowed(f"robots.txt on {host} disallows {parts.path or '/'} for {USER_AGENT_TOKEN}")
        floor = max(self._floor if min_interval is None else min_interval, float(robots.crawl_delay(USER_AGENT_TOKEN) or 0))
        self._space(host, floor)
        return self._request(url, host)

    # ------------------------------------------------------------------ internals
    def _space(self, host: str, floor: float) -> None:
        last, _ = self.state.host(host)
        if last is None:
            return
        wait = last + floor - self._clock()
        if wait <= 0:
            return
        if wait > self._max_wait:
            raise PoliteDeferral(f"polite interval for {host}", wait)
        self._sleep(wait)

    def _robots(self, scheme: str, host: str) -> robotparser.RobotFileParser:
        now = self._clock()
        row = self.state.robots_get(host)
        if row is None or now - row["fetched_at"] > self._robots_ttl:
            try:
                resp = self._transport("GET", f"{scheme}://{host}/robots.txt", {"User-Agent": self._ua}, self._timeout)
            except FetchError as exc:
                raise PoliteDeferral(f"robots.txt for {host} unreachable: {exc}", 300) from exc
            if resp.status >= 500:
                raise PoliteDeferral(f"robots.txt for {host} returned {resp.status}", 300)
            text = resp.body.decode("utf-8", errors="replace") if resp.status == 200 else ""
            self.state.robots_put(host, resp.status, text, now)
            row = {"text": text}
        rp = robotparser.RobotFileParser()
        rp.parse((row["text"] or "").splitlines())
        return rp

    def _request(self, url: str, host: str) -> FetchResult:
        cached = self.state.cache_get(url)
        headers = {"User-Agent": self._ua}
        if cached and cached["etag"]:
            headers["If-None-Match"] = cached["etag"]
        if cached and cached["last_modified"]:
            headers["If-Modified-Since"] = cached["last_modified"]
        for attempt in range(self._retries + 1):
            last_try = attempt == self._retries
            self.state.host_set(host, last_request=self._clock())
            try:
                resp = self._transport("GET", url, headers, self._timeout)
            except FetchError as exc:
                if last_try:
                    raise FetchError(f"{url}: {exc}") from exc
                self._sleep(self._backoff_delay(attempt))
                continue
            status = resp.status
            if status == 304 and cached:
                import json
                return FetchResult(304, cached["body"], json.loads(cached["headers"] or "{}"), from_cache=True)
            if 200 <= status < 300:
                if len(resp.body) > self._max_bytes:
                    raise TooLarge(f"{url}: body exceeds {self._max_bytes} bytes")
                if resp.headers.get("etag") or resp.headers.get("last-modified"):
                    self.state.cache_put(url, resp.headers.get("etag"), resp.headers.get("last-modified"), resp.body, resp.headers, self._clock())
                return FetchResult(status, resp.body, resp.headers)
            if status == 429 or status >= 500:
                ra = _retry_after(resp.headers, self._clock())
                if ra is not None and ra > self._max_wait:
                    self.state.host_set(host, blocked_until=self._clock() + ra)
                    raise HttpStatusError(status, url, retry_after=ra)
                if last_try:
                    raise HttpStatusError(status, url, retry_after=ra)
                self._sleep(ra if ra is not None else self._backoff_delay(attempt))
                continue
            raise HttpStatusError(status, url)
        raise AssertionError("unreachable")  # pragma: no cover

    def _backoff_delay(self, attempt: int) -> float:
        return self._backoff * (2 ** attempt) * (0.5 + self._rng.random())
