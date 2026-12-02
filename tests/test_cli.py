"""Command line over the Runtime for every locally runnable method (no network)."""
import json
from pathlib import Path
from triggerkit.cli import main

REPO = Path(__file__).resolve().parents[1]
ADV = REPO / "triggers/github/github-advisory-critical-published.yaml"
ADV_SAMPLES = ADV.with_name(ADV.stem + ".samples")
TERMS = REPO / "triggers/web/terms-of-service-changed.yaml"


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
    beat = REPO / "triggers/derived/backup-success-missing.yaml"
    assert main(["derive", str(beat), "--db", db, "--now", "2026-12-01T00:00:00Z"]) == 0
    assert events(capsys) == []
    assert main(["derive", str(beat), "--db", db, "--now", "2026-12-03T00:00:00Z"]) == 0
    (ev,) = events(capsys)
    assert ev["type"] == "backup.overdue"


def test_a_source_error_is_reported_with_a_nonzero_exit(tmp_path, capsys):
    bad = tmp_path / "bad.xml"
    bad.write_text("<rss><channel><item>")
    assert main(["run", str(ADV), str(bad), "--db", str(tmp_path / "s.sqlite"), "--now", "2026-12-02T12:00:00Z"]) == 1
