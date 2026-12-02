"""Polite HTTP fetcher: conditional requests, per-host spacing, robots.txt, timeouts, backoff. Mocked transport; no network."""
import random
import pytest
from triggerkit.http import (HttpState, PoliteFetcher, Response, TransportError, FetchError, RobotsDisallowed,
                             PoliteDeferral, HttpStatusError, TooLarge, DEFAULT_USER_AGENT)

URL = "https://feeds.example.com/news.atom"


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t, self.slept = t, []

    def now(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class FakeTransport:
    """routes: url -> list of Response|Exception, consumed in order; the last one repeats."""

    def __init__(self, routes):
        self.routes, self.requests = {u: list(v) for u, v in routes.items()}, []

    def __call__(self, method, url, headers, timeout):
        self.requests.append({"method": method, "url": url, "headers": dict(headers), "timeout": timeout})
        queue = self.routes.get(url)
        if queue is None:
            return Response(404, {}, b"")
        item = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(item, Exception):
            raise item
        return item


def ok(body=b"<feed/>", **headers):
    return Response(200, {k.lower().replace("_", "-"): v for k, v in headers.items()}, body)


def make(tmp_path, routes, **kw):
    clock = Clock()
    transport = FakeTransport({"https://feeds.example.com/robots.txt": [Response(404, {}, b"")], **routes})
    fetcher = PoliteFetcher(HttpState(tmp_path / "s.sqlite"), transport=transport, clock=clock.now, sleep=clock.sleep,
                            rng=random.Random(1), **kw)
    return fetcher, transport, clock


def urls(transport):
    return [r["url"] for r in transport.requests]


def test_sends_a_user_agent_that_names_the_project_and_a_timeout(tmp_path):
    f, t, _ = make(tmp_path, {URL: [ok()]}, timeout=7)
    f.get(URL)
    req = t.requests[-1]
    assert "agent-triggers" in req["headers"]["User-Agent"] and "github.com/jingchaodev/agent-triggers" in DEFAULT_USER_AGENT
    assert req["timeout"] == 7


def test_second_request_is_conditional_and_a_304_returns_the_cached_body(tmp_path):
    f, t, clock = make(tmp_path, {URL: [ok(b"<feed>v1</feed>", etag='W/"abc"', last_modified="Tue, 01 Dec 2026 10:00:00 GMT"),
                                         Response(304, {}, b"")]}, default_min_interval=0)
    first = f.get(URL)
    second = f.get(URL)
    sent = t.requests[-1]["headers"]
    assert sent["If-None-Match"] == 'W/"abc"' and sent["If-Modified-Since"] == "Tue, 01 Dec 2026 10:00:00 GMT"
    assert (first.from_cache, second.from_cache, second.status) == (False, True, 304)
    assert second.body == b"<feed>v1</feed>"


def test_no_validators_means_no_conditional_headers(tmp_path):
    f, t, _ = make(tmp_path, {URL: [ok()]}, default_min_interval=0)
    f.get(URL)
    f.get(URL)
    assert "If-None-Match" not in t.requests[-1]["headers"] and "If-Modified-Since" not in t.requests[-1]["headers"]


def test_cache_and_validators_survive_a_new_fetcher_instance(tmp_path):
    f, t, clock = make(tmp_path, {URL: [ok(b"x", etag='"e1"'), Response(304, {}, b"")]}, default_min_interval=0)
    f.get(URL)
    f2 = PoliteFetcher(HttpState(tmp_path / "s.sqlite"), transport=t, clock=clock.now, sleep=clock.sleep, default_min_interval=0)
    assert f2.get(URL).from_cache is True


def test_robots_txt_is_fetched_once_and_disallow_blocks_without_touching_the_url(tmp_path):
    robots = Response(200, {}, b"User-agent: *\nDisallow: /private/\n")
    f, t, _ = make(tmp_path, {"https://feeds.example.com/robots.txt": [robots], "https://feeds.example.com/private/a": [ok()],
                              URL: [ok()]}, default_min_interval=0)
    with pytest.raises(RobotsDisallowed):
        f.get("https://feeds.example.com/private/a")
    f.get(URL)
    f.get(URL)
    assert urls(t).count("https://feeds.example.com/robots.txt") == 1
    assert "https://feeds.example.com/private/a" not in urls(t)


def test_robots_rule_for_our_own_agent_token_beats_the_wildcard(tmp_path):
    robots = Response(200, {}, b"User-agent: *\nDisallow: /\n\nUser-agent: agent-triggers\nAllow: /\n")
    f, t, _ = make(tmp_path, {"https://feeds.example.com/robots.txt": [robots], URL: [ok()]})
    assert f.get(URL).status == 200


def test_robots_server_error_defers_instead_of_assuming_permission(tmp_path):
    f, t, _ = make(tmp_path, {"https://feeds.example.com/robots.txt": [Response(503, {}, b"")], URL: [ok()]})
    with pytest.raises(PoliteDeferral):
        f.get(URL)
    assert URL not in urls(t)


def test_robots_is_refetched_after_its_ttl(tmp_path):
    f, t, clock = make(tmp_path, {URL: [ok()]}, default_min_interval=0, robots_ttl=100)
    f.get(URL)
    clock.t += 101
    f.get(URL)
    assert urls(t).count("https://feeds.example.com/robots.txt") == 2


def test_per_host_minimum_interval_waits_when_short_and_defers_when_long(tmp_path):
    f, t, clock = make(tmp_path, {URL: [ok()], "https://feeds.example.com/b": [ok()]}, default_min_interval=10, max_wait=30)
    f.get(URL)
    f.get("https://feeds.example.com/b")  # same host, 0s later -> waits ~10s
    assert clock.slept and 9.9 <= clock.slept[-1] <= 10.0
    with pytest.raises(PoliteDeferral) as exc:
        f.get(URL, min_interval=3600)
    assert 3500 < exc.value.retry_after <= 3600


def test_other_hosts_are_not_delayed_by_this_one(tmp_path):
    other = "https://other.example.org/x"
    f, t, clock = make(tmp_path, {URL: [ok()], other: [ok()], "https://other.example.org/robots.txt": [Response(404, {}, b"")]}, default_min_interval=10)
    f.get(URL)
    f.get(other)
    assert clock.slept == []


def test_robots_crawl_delay_raises_the_floor(tmp_path):
    robots = Response(200, {}, b"User-agent: *\nCrawl-delay: 20\n")
    f, t, clock = make(tmp_path, {"https://feeds.example.com/robots.txt": [robots], URL: [ok()]}, default_min_interval=1, max_wait=60)
    f.get(URL)
    f.get(URL)
    assert 19.9 <= clock.slept[-1] <= 20


def test_spacing_is_remembered_across_fetcher_instances(tmp_path):
    f, t, clock = make(tmp_path, {URL: [ok()]}, default_min_interval=10, max_wait=30)
    f.get(URL)
    f2 = PoliteFetcher(HttpState(tmp_path / "s.sqlite"), transport=t, clock=clock.now, sleep=clock.sleep, default_min_interval=10, max_wait=30)
    f2.get(URL)
    assert clock.slept and clock.slept[-1] > 9


def test_server_errors_retry_with_exponential_backoff_and_jitter_then_succeed(tmp_path):
    f, t, clock = make(tmp_path, {URL: [Response(503, {}, b""), Response(502, {}, b""), ok()]}, retries=3, backoff_base=2, default_min_interval=0)
    assert f.get(URL).status == 200
    a, b = clock.slept[-2:]
    assert 1.0 <= a <= 3.0 and 2.0 <= b <= 6.0 and b > a * 0.9  # base 2 * 2**n with +/-50% jitter, growing


def test_persistent_server_error_raises_after_the_retry_budget(tmp_path):
    f, t, _ = make(tmp_path, {URL: [Response(500, {}, b"")]}, retries=2, default_min_interval=0)
    with pytest.raises(HttpStatusError) as exc:
        f.get(URL)
    assert exc.value.status == 500 and urls(t).count(URL) == 3


def test_network_errors_and_timeouts_are_retried_then_reported(tmp_path):
    f, t, _ = make(tmp_path, {URL: [TransportError("timed out")]}, retries=1, default_min_interval=0)
    with pytest.raises(FetchError, match="timed out"):
        f.get(URL)
    assert urls(t).count(URL) == 2


def test_client_errors_are_not_retried(tmp_path):
    f, t, _ = make(tmp_path, {URL: [Response(404, {}, b"")]}, retries=3, default_min_interval=0)
    with pytest.raises(HttpStatusError) as exc:
        f.get(URL)
    assert exc.value.status == 404 and urls(t).count(URL) == 1


def test_short_retry_after_is_honoured_inline(tmp_path):
    f, t, clock = make(tmp_path, {URL: [Response(429, {"retry-after": "5"}, b""), ok()]}, default_min_interval=0, max_wait=30)
    assert f.get(URL).status == 200
    assert clock.slept[-1] == 5


def test_long_retry_after_blocks_the_host_across_calls_without_new_requests(tmp_path):
    f, t, clock = make(tmp_path, {URL: [Response(429, {"retry-after": "900"}, b"")]}, default_min_interval=0, max_wait=30)
    with pytest.raises(HttpStatusError) as exc:
        f.get(URL)
    assert exc.value.retry_after == 900
    before = len(t.requests)
    with pytest.raises(PoliteDeferral) as d:
        f.get(URL)
    assert len(t.requests) == before and 800 < d.value.retry_after <= 900


def test_retry_after_http_date_is_understood(tmp_path):
    f, t, clock = make(tmp_path, {URL: [Response(503, {"retry-after": "Mon, 12 Jan 1970 14:00:00 GMT"}, b"")]}, retries=0, default_min_interval=0)
    clock.t = 11 * 86400 + 13 * 3600 + 0.0  # 1970-01-12 13:00:00 UTC, one hour before the date above
    with pytest.raises(HttpStatusError) as exc:
        f.get(URL)
    assert exc.value.retry_after == 3600


def test_oversized_bodies_and_non_http_schemes_are_refused(tmp_path):
    f, t, _ = make(tmp_path, {URL: [ok(b"x" * 100)]}, max_bytes=50, default_min_interval=0)
    with pytest.raises(TooLarge):
        f.get(URL)
    with pytest.raises(FetchError):
        f.get("file:///etc/passwd")
    with pytest.raises(FetchError):
        f.get("ftp://feeds.example.com/x")


def test_get_text_decodes_using_the_declared_charset_else_utf8(tmp_path):
    f, t, _ = make(tmp_path, {URL: [ok("caf\u00e9".encode("latin-1"), content_type="text/plain; charset=latin-1")]}, default_min_interval=0)
    assert f.get_text(URL) == "caf\u00e9"
