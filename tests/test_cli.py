"""Command line over the Runtime for every locally runnable method (no network)."""
import json
from pathlib import Path
from triggerkit.cli import main

REPO = Path(__file__).resolve().parents[1]
ADV = REPO / "triggers/github/github-advisory-critical-published"
ADV_SAMPLES = ADV / "samples"
TERMS = REPO / "triggers/web/terms-of-service-changed"


def events(capsys):
    return [json.loads(l) for l in capsys.readouterr().out.splitlines() if l.startswith("{")]


def test_run_a_feed_trigger_over_a_local_feed_file(tmp_path, capsys):
    code = main(["run", str(ADV), str(ADV_SAMPLES / "positive/critical-npm.xml"), "--db", str(tmp_path / "s.sqlite"),
                 "--now", "2026-12-02T12:00:00Z", "--no-baseline"])
    assert code == 0
    assert [e["fields"]["ghsa"] for e in events(capsys)] == ["GHSA-aaaa-bbbb-cccc"]


def test_feed_baseline_from_the_spec_applies_unless_disabled(tmp_path, capsys):
    code = main(["run", str(ADV), str(ADV_SAMPLES / "positive/critical-npm.xml"), "--db", str(tmp_path / "s.sqlite"), "--now", "2026-12-02T12:00:00Z"])
    assert code == 0 and events(capsys) == []


def test_run_a_content_hash_trigger_twice_over_two_page_versions(tmp_path, capsys):
    prev = tmp_path / "prev.html"
    cur = tmp_path / "cur.html"
    prev.write_text("<main>You may cancel at any time.</main>")
    cur.write_text("<main>You may cancel at any time. New clause.</main>")
    db = str(tmp_path / "s.sqlite")
    assert main(["run", str(TERMS), str(prev), "--db", db, "--now", "2026-12-01T00:00:00Z"]) == 0
    assert events(capsys) == []
    assert main(["run", str(TERMS), str(cur), "--db", db, "--now", "2026-12-02T00:00:00Z"]) == 0
    (ev,) = events(capsys)
    assert ev["type"] == "web.terms_changed"


def test_derive_runs_an_absence_trigger_over_events_already_in_the_database(tmp_path, capsys):
    db = str(tmp_path / "s.sqlite")
    beat = REPO / "triggers/derived/backup-success-missing"
    assert main(["derive", str(beat), "--db", db, "--now", "2026-12-01T00:00:00Z"]) == 0
    assert events(capsys) == []
    assert main(["derive", str(beat), "--db", db, "--now", "2026-12-03T00:00:00Z"]) == 0
    (ev,) = events(capsys)
    assert ev["type"] == "backup.overdue"


def test_a_source_error_is_reported_with_a_nonzero_exit(tmp_path, capsys):
    bad = tmp_path / "bad.xml"
    bad.write_text("<rss><channel><item>")
    assert main(["run", str(ADV), str(bad), "--db", str(tmp_path / "s.sqlite"), "--now", "2026-12-02T12:00:00Z"]) == 1


def test_run_live_fetches_through_the_polite_fetcher_and_second_run_is_conditional(tmp_path, capsys):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import yaml
    seen = []
    feed = (b'<rss><channel><item><title>Big outage</title><guid>g1</guid><pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>')

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            seen.append((self.path, self.headers.get("If-None-Match"), self.headers.get("User-Agent")))
            if self.path == "/feed.xml":
                if self.headers.get("If-None-Match") == '"v1"':
                    self.send_response(304)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("ETag", '"v1"')
                self.send_header("Content-Length", str(len(feed)))
                self.end_headers()
                self.wfile.write(feed)
            else:
                self.send_response(404)
                self.end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        trig = {"spec_version": 1, "id": "live-demo", "source": "statuspage",
                "observe": {"method": "feed_item", "url_template": "http://127.0.0.1:{port}/feed.xml", "params": {"port": "0"}},
                "match": {"version": 1, "rules": {"field": "title", "op": "icontains", "value": "outage"}},
                "event": {"type": "demo.outage", "summary": "{title}"}, "polite": {"min_interval": "PT0S"}}
        from triggerkit.spec import write_trigger
        y = write_trigger({**trig, "description": "Demo outage feed for the loopback test."}, tmp_path / "live-demo")
        args = ["run", str(y), "--live", "--param", f"port={srv.server_address[1]}", "--db", str(tmp_path / "s.sqlite"), "--now", "2026-12-02T12:00:00Z"]
        assert main(args) == 0
        assert [e["fields"]["summary"] for e in events(capsys)] == ["Big outage"]
        assert main(args) == 0 and events(capsys) == []
    finally:
        srv.shutdown()
    feeds = [s for s in seen if s[0] == "/feed.xml"]
    assert feeds[0][1] is None and feeds[1][1] == '"v1"' and "agent-triggers" in feeds[0][2]
    assert ("/robots.txt", None, feeds[0][2]) in seen
