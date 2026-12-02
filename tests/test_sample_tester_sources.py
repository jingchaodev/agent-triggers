"""Seam 1 again: the same tester must accept feed and JSON Items, not just email."""
import copy
from tools.sample_tester import check_path
from tests.helpers import make_trigger, BASE

FEED_SPEC = {
    "spec_version": 1, "id": "demo-status-incident", "title": "Demo status incident",
    "description": "Fires on an incident that names the API component.",
    "source": "statuspage",
    "observe": {"method": "feed_item", "url_template": "https://{host}/history.rss", "params": {"host": "status.example.com"}},
    "match": {"version": 1, "rules": {"all": [
        {"field": "summary", "op": "icontains", "value": "api"},
        {"not": {"field": "title", "op": "regex", "value": "(?i)^resolved"}}]},
        "extract": {"component": {"from": "summary", "regex": "(?i)component: (?P<c>[A-Za-z ]+)", "group": 1}}},
    "event": {"type": "cloud.incident_opened", "summary": "Incident: {title}"},
    "action": {"kind": "notify", "read_only": True},
    "samples": {"items": [
        {"file": "positive/p1.xml", "expect": "match", "provenance": "synthetic", "why": "investigating API", "fields": {"component": "API"}},
        {"file": "negative/n1.xml", "expect": "no_match", "provenance": "synthetic", "why": "resolved notice"}]},
    "verification": {"status": "draft", "last_verified": None, "verifier": None, "evidence": ["synthetic_samples"], "known_failures": []},
}
ITEM = "<item><title>{t}</title><link>https://status.example.com/incidents/{n}</link><guid>inc-{n}</guid><pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate><description>{d}</description></item>"
FEED_FILES = {
    "positive/p1.xml": ITEM.format(t="Elevated errors", n=1, d="Investigating. Component: API"),
    "negative/n1.xml": ITEM.format(t="Resolved: Elevated errors", n=2, d="Component: API. This incident has been resolved."),
}

JSON_SPEC = {
    "spec_version": 1, "id": "demo-release-published", "title": "Demo release published",
    "description": "Fires on a published stable release.", "source": "github",
    "observe": {"method": "json_item", "url_template": "https://api.example.com/repos/{owner}/{repo}/releases", "id_field": "id", "time_field": "published_at"},
    "match": {"version": 1, "rules": {"all": [
        {"field": "draft", "op": "equals", "value": False}, {"field": "prerelease", "op": "equals", "value": False}]},
        "extract": {"tag": {"from": "tag_name", "regex": "^v?(.+)$", "group": 1}}},
    "event": {"type": "software.release_published", "summary": "Release {tag}"},
    "action": {"kind": "notify", "read_only": True},
    "samples": {"items": [
        {"file": "positive/p1.json", "expect": "match", "provenance": "synthetic", "why": "stable", "fields": {"tag": "1.4.0"}},
        {"file": "negative/n1.json", "expect": "no_match", "provenance": "synthetic", "why": "pre-release"}]},
    "verification": {"status": "draft", "last_verified": None, "verifier": None, "evidence": ["synthetic_samples"], "known_failures": []},
}
JSON_FILES = {
    "positive/p1.json": '{"id": 11, "tag_name": "v1.4.0", "draft": false, "prerelease": false, "published_at": "2026-12-01T10:00:00Z"}',
    "negative/n1.json": '{"id": 12, "tag_name": "v1.5.0-rc1", "draft": false, "prerelease": true, "published_at": "2026-12-01T11:00:00Z"}',
}


def test_feed_item_trigger_passes_with_its_samples(tmp_path):
    (report,) = check_path(make_trigger(tmp_path, FEED_SPEC, FEED_FILES, source_dir="statuspage"))
    assert report.problems == []


def test_feed_item_false_alarm_is_reported(tmp_path):
    spec = copy.deepcopy(FEED_SPEC)
    spec["match"]["rules"] = {"field": "summary", "op": "icontains", "value": "api"}  # forgot the Resolved exclusion
    (report,) = check_path(make_trigger(tmp_path, spec, FEED_FILES, source_dir="statuspage"))
    assert any("negative/n1.xml" in p and "false alarm" in p for p in report.problems)


def test_json_item_trigger_passes_with_its_samples(tmp_path):
    (report,) = check_path(make_trigger(tmp_path, JSON_SPEC, JSON_FILES, source_dir="github"))
    assert report.problems == []


def test_json_prerelease_matched_by_loose_rule_is_a_false_alarm(tmp_path):
    spec = copy.deepcopy(JSON_SPEC)
    spec["match"]["rules"] = {"field": "draft", "op": "equals", "value": False}
    (report,) = check_path(make_trigger(tmp_path, spec, JSON_FILES, source_dir="github"))
    assert any("negative/n1.json" in p and "false alarm" in p for p in report.problems)
