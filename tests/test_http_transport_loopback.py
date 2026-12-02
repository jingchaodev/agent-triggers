"""The real urllib transport against a loopback server in this process (no external network)."""
import gzip
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import pytest
from triggerkit.http import HttpState, PoliteFetcher, FetchError, TooLarge, HttpStatusError

BODY = b"<rss><channel></channel></rss>" * 10
SEEN = []


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        SEEN.append((self.path, dict(self.headers)))
        if self.path == "/ok":
            if self.headers.get("If-None-Match") == '"v1"':
                self.send_response(304)
                self.end_headers()
                return
            z = gzip.compress(BODY)
            self.send_response(200)
            self.send_header("ETag", '"v1"')
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
            self.send_header("Content-Length", str(len(z)))
            self.end_headers()
            self.wfile.write(z)
        elif self.path == "/slow":
            time.sleep(1.5)
            self.send_response(200)
            self.end_headers()
        elif self.path == "/big":
            self.send_response(200)
            self.send_header("Content-Length", "5000")
            self.end_headers()
            self.wfile.write(b"x" * 5000)
        elif self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
        elif self.path == "/boom":
            self.send_response(500)
            self.end_headers()
        else:
            self.send_response(404)
            self.end_headers()


@pytest.fixture(scope="module")
def base():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def fetcher(tmp_path, **kw):
    return PoliteFetcher(HttpState(tmp_path / "s.sqlite"), default_min_interval=0, **kw)


def test_gzip_is_decoded_validators_are_stored_and_the_second_request_is_a_304(tmp_path, base):
    f = fetcher(tmp_path)
    first = f.get(base + "/ok")
    second = f.get(base + "/ok")
    assert first.body == BODY and first.status == 200
    assert second.from_cache and second.body == BODY
    assert "agent-triggers" in SEEN[-1][1]["User-Agent"] and SEEN[-1][1]["If-None-Match"] == '"v1"'


def test_redirects_are_followed(tmp_path, base):
    assert fetcher(tmp_path).get(base + "/moved").body == BODY


def test_a_slow_server_hits_the_timeout_and_is_reported(tmp_path, base):
    with pytest.raises(FetchError):
        fetcher(tmp_path, timeout=0.3, retries=0).get(base + "/slow")


def test_oversized_bodies_are_cut_off_and_refused(tmp_path, base):
    with pytest.raises(TooLarge):
        fetcher(tmp_path, max_bytes=1000).get(base + "/big")


def test_server_error_is_retried_then_raised(tmp_path, base):
    n = sum(1 for p, _ in SEEN if p == "/boom")
    with pytest.raises(HttpStatusError):
        fetcher(tmp_path, retries=1, backoff_base=0.01).get(base + "/boom")
    assert sum(1 for p, _ in SEEN if p == "/boom") - n == 2


def test_connection_refused_is_a_fetch_error(tmp_path):
    with pytest.raises(FetchError):
        fetcher(tmp_path, retries=0, timeout=1).get("http://127.0.0.1:9/x")
