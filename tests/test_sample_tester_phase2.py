"""Seam 1: the sample tester understands feeds, snapshots (list diff, content hash) and combination timelines."""
import copy
import json
from tools.sample_tester import check_path
from tests.helpers import make_trigger

SAMPLES = lambda p, n, pf=None: {"items": [
    {"file": p, "expect": "match", "provenance": "synthetic", "why": "the positive case", **({"fields": pf} if pf else {})},
    {"file": n, "expect": "no_match", "provenance": "synthetic", "why": "the negative case"}]}
VERIF = {"status": "draft", "last_verified": None, "verifier": None, "evidence": ["synthetic_samples"], "known_failures": []}


def spec(id_, source, observe, event_type, match=None, samples=None):
    s = {"spec_version": 1, "id": id_, "title": id_.replace("-", " ").title(), "description": "Phase two test trigger for " + id_,
         "source": source, "observe": observe, "event": {"type": event_type, "summary": "x {title}"},
         "action": {"kind": "notify", "read_only": True}, "samples": samples, "verification": copy.deepcopy(VERIF)}
    if match:
        s["match"] = match
    return s


def run(tmp_path, s, files, source_dir):
    (report,) = check_path(make_trigger(tmp_path, s, files, source_dir=source_dir))
    return report.problems


# ------------------------------------------------------------------ feeds
FEED = lambda *titles: ('<rss version="2.0"><channel>' + "".join(
    f"<item><title>{t}</title><guid>{i}</guid><link>https://example.com/{i}</link><pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate></item>"
    for i, t in enumerate(titles)) + "</channel></rss>")
FEED_SPEC = spec("demo-advisory", "github", {"method": "feed_item", "url_template": "https://example.com/feed.atom"}, "security.advisory",
                 {"version": 1, "rules": {"field": "title", "op": "icontains", "value": "critical"}},
                 SAMPLES("positive/feed.xml", "negative/feed.xml"))


def test_whole_feed_samples_match_when_any_entry_matches(tmp_path):
    files = {"positive/feed.xml": FEED("Low thing", "CRITICAL thing"), "negative/feed.xml": FEED("Low thing", "Medium thing")}
    assert run(tmp_path, FEED_SPEC, files, "github") == []


def test_whole_feed_negative_sample_with_a_matching_entry_is_a_false_alarm(tmp_path):
    files = {"positive/feed.xml": FEED("CRITICAL"), "negative/feed.xml": FEED("Low", "critical bug")}
    assert any("false alarm" in p for p in run(tmp_path, FEED_SPEC, files, "github"))


# ------------------------------------------------------------------ snapshots
def snap(prev, cur):
    return f"--- previous ---\n{prev}\n--- current ---\n{cur}\n"


LIST_SPEC = spec("demo-jobs", "web",
                 {"method": "list_diff", "url_template": "https://example.com/jobs", "id_group": "link",
                  "item_regex": r'<li><a href="(?P<link>[^"]+)">(?P<title>[^<]+)</a></li>'}, "jobs.posting_new",
                 {"version": 1, "rules": {"field": "title", "op": "icontains", "value": "engineer"}},
                 SAMPLES("positive/new.snap", "negative/same.snap", {"title": None}))
LIST_SPEC["samples"]["items"][0].pop("fields")


def test_list_diff_snapshot_samples(tmp_path):
    files = {"positive/new.snap": snap('<li><a href="/1">Cook</a></li>', '<li><a href="/1">Cook</a></li><li><a href="/2">Staff Engineer</a></li>'),
             "negative/same.snap": snap('<li><a href="/1">Cook</a></li>', '<li><a href="/1">Cook</a></li><li><a href="/2">Barista</a></li>')}
    assert run(tmp_path, LIST_SPEC, files, "web") == []


def test_list_diff_snapshot_with_no_new_row_is_a_miss_for_a_positive_sample(tmp_path):
    same = snap('<li><a href="/1">Engineer</a></li>', '<li><a href="/1">Engineer</a></li>')
    files = {"positive/new.snap": same, "negative/same.snap": same}
    assert any("missed" in p for p in run(tmp_path, LIST_SPEC, files, "web"))


def test_snapshot_without_both_sections_is_reported(tmp_path):
    files = {"positive/new.snap": "just text", "negative/same.snap": snap("a", "b")}
    assert any("previous" in p and "current" in p for p in run(tmp_path, LIST_SPEC, files, "web"))


HASH_SPEC = spec("demo-terms", "web",
                 {"method": "content_hash", "url_template": "https://example.com/terms", "ignore": [r"Updated \d+"],
                  "number": {"regex": r"Fee: \$(\d+)", "group": 1}}, "web.content_changed",
                 {"version": 1, "rules": {"all": [{"field": "changed", "op": "equals", "value": True}, {"field": "number", "op": "gt", "value": 10}]}},
                 SAMPLES("positive/fee.snap", "negative/date.snap"))
HASH_SPEC["samples"]["items"][0].pop("fields", None)


def test_content_hash_snapshots_honour_ignore_and_number_threshold(tmp_path):
    files = {"positive/fee.snap": snap("Updated 1 Fee: $5", "Updated 1 Fee: $15"),
             "negative/date.snap": snap("Updated 1 Fee: $15", "Updated 2 Fee: $15")}
    assert run(tmp_path, HASH_SPEC, files, "web") == []


def test_content_hash_number_below_threshold_is_no_match(tmp_path):
    files = {"positive/fee.snap": snap("Fee: $5", "Fee: $8"), "negative/date.snap": snap("Fee: $15", "Updated 2 Fee: $15")}
    assert any("sample positive/fee.snap: missed" in p for p in run(tmp_path, HASH_SPEC, files, "web"))


# ------------------------------------------------------------------ combination / heartbeat timelines
def ev(type_, id_, time, **fields):
    return {"source": "email", "account": "a", "type": type_, "id": id_, "time": time, "fields": fields, "raw_ref": None}


COMBO_SPEC = spec("demo-unrecovered", "derived",
                  {"method": "combination", "mode": "a_and_not_b", "within": "P3D", "correlate_on": "vendor",
                   "a": {"event_type": "billing.failed"}, "b": {"event_type": "billing.ok"}}, "billing.unrecovered",
                  samples=SAMPLES("positive/open.json", "negative/recovered.json", {"vendor": "Acme"}))


def test_combination_timeline_samples_including_expected_fields(tmp_path):
    failed = ev("billing.failed", "p1", "2026-12-01T09:00:00Z", vendor="Acme")
    files = {"positive/open.json": json.dumps({"now": "2026-12-09T00:00:00Z", "events": [failed]}),
             "negative/recovered.json": json.dumps({"now": "2026-12-09T00:00:00Z",
                                                    "events": [failed, ev("billing.ok", "s1", "2026-12-02T09:00:00Z", vendor="Acme")]})}
    assert run(tmp_path, COMBO_SPEC, files, "derived") == []


def test_combination_positive_that_does_not_fire_is_a_miss_and_wrong_field_is_reported(tmp_path):
    failed = ev("billing.failed", "p1", "2026-12-01T09:00:00Z", vendor="Other")
    files = {"positive/open.json": json.dumps({"now": "2026-12-09T00:00:00Z", "events": [failed]}),
             "negative/recovered.json": json.dumps({"now": "2026-12-02T00:00:00Z", "events": [failed]})}
    problems = run(tmp_path, COMBO_SPEC, files, "derived")
    assert any("field 'vendor' expected 'Acme', got 'Other'" in p for p in problems)


def test_heartbeat_timeline_supports_since(tmp_path):
    s = spec("demo-heartbeat", "derived", {"method": "absence", "mode": "heartbeat", "expect_event_type": "backup.ok", "every": "P1D"},
             "backup.overdue", samples=SAMPLES("positive/never.json", "negative/fresh.json"))
    files = {"positive/never.json": json.dumps({"now": "2026-12-03T00:00:00Z", "since": "2026-12-01T00:00:00Z", "events": []}),
             "negative/fresh.json": json.dumps({"now": "2026-12-03T00:00:00Z", "since": "2026-12-01T00:00:00Z",
                                                "events": [ev("backup.ok", "b", "2026-12-02T20:00:00Z")]})}
    assert run(tmp_path, s, files, "derived") == []


# ------------------------------------------------------------------ schema and structure
def schema_problems(tmp_path, s, source_dir):
    files = {"positive/a.json": "{}", "negative/b.json": "{}"}
    return run(tmp_path, s, files, source_dir)


def test_list_diff_requires_item_regex_and_url(tmp_path):
    bad = copy.deepcopy(LIST_SPEC)
    del bad["observe"]["item_regex"]
    assert schema_problems(tmp_path, bad, "web")


def test_combination_requires_both_sides_and_a_correlation(tmp_path):
    for drop in ("b", "correlate_on", "within", "mode"):
        bad = copy.deepcopy(COMBO_SPEC)
        del bad["observe"][drop]
        assert schema_problems(tmp_path / drop, bad, "derived"), drop


def test_combination_and_absence_must_be_derived_and_must_not_carry_match(tmp_path):
    with_match = copy.deepcopy(COMBO_SPEC)
    with_match["match"] = {"version": 1, "rules": {"field": "x", "op": "exists"}}
    assert schema_problems(tmp_path / "a", with_match, "derived")
    wrong_source = copy.deepcopy(COMBO_SPEC)
    wrong_source["source"] = "email"
    assert schema_problems(tmp_path / "b", wrong_source, "email")


def test_heartbeat_needs_every_and_anchor_mode_still_needs_its_fields(tmp_path):
    hb = spec("demo-hb", "derived", {"method": "absence", "mode": "heartbeat", "expect_event_type": "x.y"}, "x.late",
              samples=SAMPLES("positive/a.json", "negative/b.json"))
    assert schema_problems(tmp_path / "a", hb, "derived")
    anchor = spec("demo-anchor", "derived", {"method": "absence", "expect_event_type": "x.y", "every": "P1D"}, "x.late",
                  samples=SAMPLES("positive/a.json", "negative/b.json"))
    assert schema_problems(tmp_path / "b", anchor, "derived")


def test_unknown_id_group_and_bad_regexes_are_reported(tmp_path):
    bad = copy.deepcopy(LIST_SPEC)
    bad["observe"]["id_group"] = "nope"
    assert any("id_group" in p for p in schema_problems(tmp_path / "a", bad, "web"))
    bad2 = copy.deepcopy(HASH_SPEC)
    bad2["observe"]["region_regex"] = "(unclosed"
    assert any("region_regex" in p for p in schema_problems(tmp_path / "b", bad2, "web"))
    bad3 = copy.deepcopy(HASH_SPEC)
    bad3["observe"]["ignore"] = ["[bad"]
    assert any("ignore" in p for p in schema_problems(tmp_path / "c", bad3, "web"))


JSON_LIST_SPEC = spec("demo-json-jobs", "web",
                      {"method": "list_diff", "url_template": "https://example.com/{board}/jobs", "params": {"board": "demo"}, "format": "json",
                       "array_path": "jobs", "id_field": "id"}, "jobs.posting_new",
                      {"version": 1, "rules": {"field": "location.name", "op": "icontains", "value": "remote"}},
                      SAMPLES("positive/new.snap", "negative/same.snap"))


def jobs_json(*rows):
    return json.dumps({"jobs": [{"id": i, "title": t, "location": {"name": loc}} for i, t, loc in rows]})


def test_json_list_diff_snapshot_samples_and_schema(tmp_path):
    files = {"positive/new.snap": snap(jobs_json((1, "A", "Berlin")), jobs_json((1, "A", "Berlin"), (2, "B", "Remote, EU"))),
             "negative/same.snap": snap(jobs_json((1, "A", "Berlin")), jobs_json((1, "A", "Berlin"), (2, "B", "Austin")))}
    assert run(tmp_path, JSON_LIST_SPEC, files, "web") == []


def test_json_list_diff_requires_id_field_and_regex_mode_still_requires_item_regex(tmp_path):
    bad = copy.deepcopy(JSON_LIST_SPEC)
    del bad["observe"]["id_field"]
    assert any("id_field" in p for p in schema_problems(tmp_path / "a", bad, "web"))
    bad2 = copy.deepcopy(JSON_LIST_SPEC)
    bad2["observe"]["format"] = "regex"
    assert any("item_regex" in p for p in schema_problems(tmp_path / "b", bad2, "web"))
    bad3 = copy.deepcopy(JSON_LIST_SPEC)
    bad3["observe"]["format"] = "xml"
    assert schema_problems(tmp_path / "c", bad3, "web")
