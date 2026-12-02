"""JSON list source (json_item), list_diff over JSON, and building live sources from a Trigger via the polite fetcher."""
import json
import random
import pytest
from triggerkit.http import HttpState, PoliteFetcher, Response
from triggerkit.live import observe_url, live_source
from triggerkit.runtime import Runtime
from triggerkit.snapshot_sources import ListDiffSource
from triggerkit.sources import JsonListSource, SourceError

NOW = "2026-12-02T12:00:00Z"
RELEASES = [
    {"id": 11, "tag_name": "v1.0.0", "draft": False, "prerelease": False, "published_at": "2026-11-01T10:00:00Z", "name": "One"},
    {"id": 12, "tag_name": "v1.1.0-rc1", "draft": False, "prerelease": True, "published_at": "2026-11-20T10:00:00Z", "name": "RC"},
    {"id": 13, "tag_name": "v1.1.0", "draft": False, "prerelease": False, "published_at": "2026-11-30T10:00:00-08:00", "name": "Two"},
    {"id": 14, "tag_name": "v2.0.0", "draft": True, "prerelease": False, "published_at": None, "name": "Unpublished"},
]
OBS = {"method": "json_item", "url_template": "https://api.example.com/repos/{owner}/{repo}/releases", "id_field": "id",
       "time_field": "published_at", "params": {"owner": "o", "repo": "r"}}
RELEASE_TRIGGER = {"id": "rel", "source": "github", "observe": OBS,
                   "match": {"version": 1, "rules": {"all": [{"field": "draft", "op": "equals", "value": False},
                                                              {"field": "prerelease", "op": "equals", "value": False}]},
                             "extract": {"version": {"from": "tag_name", "regex": "^v?(.+)$", "group": 1}}},
                   "event": {"type": "software.release_published", "summary": "Release {version}: {name}"}}


def test_json_list_source_returns_items_oldest_first_with_normalised_times_and_a_cursor():
    src = JsonListSource(lambda: json.dumps(RELEASES), OBS, account="gh", observed_at=NOW)
    items, cursor = src.fetch(None)
    items = list(items)
    assert [i.id for i in items] == ["11", "12", "13", "14"]
    by_id = {i.id: i for i in items}
    assert by_id["13"].time == "2026-11-30T18:00:00Z"
    assert by_id["14"].time == NOW  # null time falls back to the observation time
    assert by_id["11"].fields["tag_name"] == "v1.0.0"
    again, cursor2 = src.fetch(cursor)
    assert list(again) == []


def test_json_list_source_array_path_epoch_millis_and_bad_shapes():
    obs = {"method": "json_item", "url_template": "x", "id_field": "id", "time_field": "createdAt", "array_path": "data.items"}
    text = json.dumps({"data": {"items": [{"id": "a", "createdAt": 1788199939703}]}})
    (item,) = list(JsonListSource(lambda: text, obs, "x", NOW).fetch(None)[0])
    assert item.time == "2026-08-31T18:12:19Z"
    with pytest.raises(SourceError):
        list(JsonListSource(lambda: "{}", obs, "x", NOW).fetch(None)[0])
    with pytest.raises(SourceError):
        list(JsonListSource(lambda: "not json", obs, "x", NOW).fetch(None)[0])
    with pytest.raises(SourceError):
        list(JsonListSource(lambda: json.dumps([{"nope": 1}]), {**obs, "array_path": None}, "x", NOW).fetch(None)[0])


def test_runtime_emits_only_published_stable_releases_once(tmp_path):
    rt = Runtime(tmp_path / "s.sqlite")
    src = JsonListSource(lambda: json.dumps(RELEASES), OBS, account="gh", observed_at=NOW)
    first = rt.run_once(RELEASE_TRIGGER, src, now=NOW)
    second = rt.run_once(RELEASE_TRIGGER, src, now=NOW)
    assert (first.emitted, second.emitted) == (2, 0)
    assert sorted(e["fields"]["version"] for e in rt.events("rel")) == ["1.0.0", "1.1.0"]


# ------------------------------------------------------------------ list_diff over JSON
JOBS_OBS = {"method": "list_diff", "url_template": "https://boards.example.com/{board}/jobs", "format": "json",
            "array_path": "jobs", "id_field": "id"}


def jobs(*rows):
    return json.dumps({"jobs": [{"id": i, "title": t, "location": {"name": loc}, "absolute_url": f"https://boards.example.com/x/{i}"} for i, t, loc in rows], "meta": {"total": len(rows)}})


def test_json_list_diff_baselines_then_emits_new_ids_with_nested_fields(tmp_path):
    trig = {"id": "jobs", "source": "web", "observe": JOBS_OBS,
            "match": {"version": 1, "rules": {"field": "title", "op": "icontains", "value": "engineer"}},
            "event": {"type": "jobs.posting_new", "summary": "New: {title} ({location.name})", "fields": ["title"]}}
    rt = Runtime(tmp_path / "s.sqlite")
    page = {"v": jobs((1, "Cook", "A"), (2, "Engineer", "B"))}
    make = lambda at: ListDiffSource(lambda: page["v"], JOBS_OBS, "web", at)
    first = rt.run_once(trig, make(NOW), now=NOW)
    page["v"] = jobs((1, "Cook", "A"), (2, "Engineer", "B"), (3, "Staff Engineer", "Remote"), (4, "Barista", "C"))
    second = rt.run_once(trig, make("2026-12-03T00:00:00Z"), now="2026-12-03T00:00:00Z")
    assert (first.items_seen, first.emitted, second.items_seen, second.emitted) == (0, 0, 2, 1)
    assert rt.events("jobs")[0]["id"] == "3"


def test_json_list_diff_shape_errors_are_source_errors(tmp_path):
    with pytest.raises(SourceError):
        ListDiffSource(lambda: "<html>", JOBS_OBS, "web", NOW).fetch(None)
    with pytest.raises(SourceError):
        ListDiffSource(lambda: json.dumps({"other": []}), JOBS_OBS, "web", NOW).fetch(None)


def test_json_list_diff_allows_an_empty_list():
    items, cursor = ListDiffSource(lambda: json.dumps({"jobs": []}), JOBS_OBS, "web", NOW).fetch(None)
    assert list(items) == [] and json.loads(cursor) == []


# ------------------------------------------------------------------ live wiring
def test_observe_url_fills_params_and_overrides_win():
    assert observe_url(OBS) == "https://api.example.com/repos/o/r/releases"
    assert observe_url(OBS, {"repo": "other"}) == "https://api.example.com/repos/o/other/releases"
    with pytest.raises(ValueError, match="owner"):
        observe_url({**OBS, "params": {}})
    with pytest.raises(ValueError):
        observe_url({**OBS, "url_template": "ftp://x/{owner}/{repo}"}, {"owner": "a", "repo": "b"})
    with pytest.raises(ValueError):
        observe_url(OBS, {"repo": "a b\nc"})


class T:
    def __init__(self, bodies):
        self.bodies, self.calls = bodies, []

    def __call__(self, method, url, headers, timeout):
        self.calls.append((url, headers))
        if url.endswith("/robots.txt"):
            return Response(404, {}, b"")
        body = self.bodies.pop(0) if len(self.bodies) > 1 else self.bodies[0]
        return Response(200, {"etag": '"e"'}, body.encode())


def test_live_source_runs_a_json_trigger_through_the_fetcher_and_passes_the_trigger_interval(tmp_path):
    t = T([json.dumps(RELEASES)])
    slept = []
    clock = [1000.0]
    f = PoliteFetcher(HttpState(tmp_path / "s.sqlite"), transport=t, clock=lambda: clock[0], sleep=lambda s: slept.append(s) or clock.__setitem__(0, clock[0] + s),
                      default_min_interval=0, rng=random.Random(1))
    trig = dict(RELEASE_TRIGGER, polite={"min_interval": "PT20S"})
    rt = Runtime(tmp_path / "s.sqlite")
    rt.run_once(trig, live_source(trig, f, "gh", NOW), now=NOW)
    rt.run_once(trig, live_source(trig, f, "gh", NOW), now=NOW)  # second call within 20 s: must wait the trigger's interval
    assert t.calls[1][0] == "https://api.example.com/repos/o/r/releases"
    assert slept and 19 <= slept[-1] <= 20


def test_live_source_covers_feed_list_diff_and_content_hash_and_rejects_others(tmp_path):
    f = PoliteFetcher(HttpState(tmp_path / "s.sqlite"), transport=T(["<rss><channel><item><title>t</title><guid>g</guid></item></channel></rss>"]), default_min_interval=0)
    for method, extra in (("feed_item", {}), ("content_hash", {}), ("list_diff", {"item_regex": r"(?P<id>g)"})):
        trig = {"id": "x", "source": "web", "observe": {"method": method, "url_template": "https://x.example.com/a", **extra}}
        assert live_source(trig, f, "a", NOW) is not None
    with pytest.raises(ValueError):
        live_source({"id": "x", "source": "email", "observe": {"method": "email_message"}}, f, "a", NOW)


def test_summary_templates_support_dotted_paths_and_keep_unknown_placeholders():
    from triggerkit.runtime import render_summary
    assert render_summary("{title} in {location.name} ({nope}) {n}", {"title": "T", "location": {"name": "L"}, "n": 3}) == "T in L ({nope}) 3"
