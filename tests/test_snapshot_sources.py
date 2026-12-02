"""Source contract for page-snapshot adapters (list id diff, content hash), exercised through the Runtime."""
import copy
import pytest
from triggerkit.runtime import Runtime
from triggerkit.snapshot_sources import ListDiffSource, ContentHashSource

T0, T1, T2, T3 = ("2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z", "2026-12-04T00:00:00Z")

JOBS_OBS = {"method": "list_diff", "url_template": "https://x/jobs",
            "item_regex": r'<li><a href="(?P<link>[^"]+)">(?P<title>[^<]+)</a>(?: <i>(?P<place>[^<]*)</i>)?</li>',
            "id_group": "link"}


def jobs_page(*rows):
    return "<ul>" + "".join(f'<li><a href="/j/{n}">{t}</a> <i>{p}</i></li>' for n, t, p in rows) + "</ul>"


A = (1, "Staff Engineer", "Remote")
B = (2, "Recruiter", "Austin")
C = (3, "Principal Engineer", "Remote")

LIST_TRIGGER = {"id": "demo-jobs", "source": "web", "observe": JOBS_OBS,
                "match": {"version": 1, "rules": {"field": "title", "op": "icontains", "value": "engineer"}},
                "event": {"type": "jobs.posting_new", "summary": "New: {title} ({place})"}}


def run(rt, trigger, page, observe=None, at=T0):
    obs = observe or trigger["observe"]
    return rt.run_once(trigger, ListDiffSource(lambda: page, obs, account="web", observed_at=at), now=at)


@pytest.fixture
def rt(tmp_path):
    return Runtime(tmp_path / "s.sqlite")


def test_first_run_is_a_baseline_and_emits_nothing_but_remembers_the_ids(rt):
    rep = run(rt, LIST_TRIGGER, jobs_page(A, B))
    assert (rep.items_seen, rep.emitted) == (0, 0)
    assert rt.cursor("demo-jobs") is not None


def test_new_matching_listing_after_baseline_emits_one_event_with_group_fields(rt):
    run(rt, LIST_TRIGGER, jobs_page(A, B), at=T0)
    rep = run(rt, LIST_TRIGGER, jobs_page(A, B, C), at=T1)
    assert (rep.items_seen, rep.emitted) == (1, 1)
    (ev,) = rt.events("demo-jobs")
    assert ev["id"] == "/j/3" and ev["time"] == T1
    assert ev["fields"]["summary"] == "New: Principal Engineer (Remote)"


def test_new_listing_that_fails_the_rules_is_seen_but_not_emitted(rt):
    run(rt, LIST_TRIGGER, jobs_page(A), at=T0)
    rep = run(rt, LIST_TRIGGER, jobs_page(A, B), at=T1)
    assert (rep.items_seen, rep.emitted) == (1, 0)


def test_removed_listing_does_not_fire_and_a_returning_one_is_not_new_again(rt):
    run(rt, LIST_TRIGGER, jobs_page(A, C), at=T0)
    gone = run(rt, LIST_TRIGGER, jobs_page(A), at=T1)
    back = run(rt, LIST_TRIGGER, jobs_page(A, C), at=T2)
    assert (gone.items_seen, back.items_seen) == (0, 0)


def test_unchanged_page_emits_nothing(rt):
    run(rt, LIST_TRIGGER, jobs_page(A, B), at=T0)
    assert run(rt, LIST_TRIGGER, jobs_page(A, B), at=T1).items_seen == 0


def test_baseline_can_be_disabled_to_emit_everything_on_the_first_run(rt):
    obs = dict(JOBS_OBS, baseline_first_run=False)
    rep = run(rt, LIST_TRIGGER, jobs_page(A, B, C), observe=obs)
    assert (rep.items_seen, rep.emitted) == (3, 2)


def test_duplicate_rows_on_one_page_count_once(rt):
    run(rt, LIST_TRIGGER, jobs_page(A), at=T0)
    assert run(rt, LIST_TRIGGER, jobs_page(A, C, C), at=T1).items_seen == 1


def test_page_that_suddenly_matches_no_rows_is_a_source_error_not_everything_removed(rt):
    run(rt, LIST_TRIGGER, jobs_page(A, B), at=T0)
    before = rt.cursor("demo-jobs")
    rep = run(rt, LIST_TRIGGER, "<html>We have redesigned our careers page</html>", at=T1)
    assert rep.error is not None and "no rows" in rep.error
    assert rt.cursor("demo-jobs") == before


def test_seen_ids_are_capped_so_the_cursor_cannot_grow_forever(rt):
    obs = dict(JOBS_OBS, max_ids=2)
    run(rt, LIST_TRIGGER, jobs_page(A), observe=obs, at=T0)
    run(rt, LIST_TRIGGER, jobs_page(A, B, C), observe=obs, at=T1)
    import json
    assert len(json.loads(rt.cursor("demo-jobs"))) == 2


# ----------------------------------------------------------------------------- content hash
PAGE = ("<html><head><script>var t=1;</script></head><body><nav>menu</nav><main>"
        "<h1>Terms</h1><p>Last updated: 1 Dec 2026</p><p>You agree to arbitration.</p></main><footer>(c) 2026</footer></body></html>")
HASH_OBS = {"method": "content_hash", "url_template": "https://x/terms",
            "region_regex": r"(?s)<main>(.*?)</main>", "ignore": [r"(?i)last updated:[^<]*?(?=\s*You|$)"]}
HASH_TRIGGER = {"id": "demo-terms", "source": "web", "observe": HASH_OBS,
                "match": {"version": 1, "rules": {"field": "changed", "op": "equals", "value": True}},
                "event": {"type": "web.content_changed", "summary": "Changed: {hash}"}}


def hrun(rt, page, observe=None, trigger=None, at=T0):
    trig = trigger or HASH_TRIGGER
    obs = observe or trig["observe"]
    return rt.run_once(trig, ContentHashSource(lambda: page, obs, account="web", observed_at=at), now=at)


def test_hash_first_run_is_a_baseline(rt):
    rep = hrun(rt, PAGE)
    assert (rep.items_seen, rep.emitted) == (0, 0) and rt.cursor("demo-terms")


def test_identical_page_emits_nothing(rt):
    hrun(rt, PAGE, at=T0)
    assert hrun(rt, PAGE, at=T1).items_seen == 0


def test_change_inside_the_region_emits_one_event(rt):
    hrun(rt, PAGE, at=T0)
    rep = hrun(rt, PAGE.replace("arbitration", "binding arbitration and a class-action waiver"), at=T1)
    assert (rep.items_seen, rep.emitted) == (1, 1)
    assert rt.events("demo-terms")[0]["fields"]["summary"].startswith("Changed: ")


def test_change_only_in_ignored_date_stamp_emits_nothing(rt):
    hrun(rt, PAGE, at=T0)
    assert hrun(rt, PAGE.replace("1 Dec 2026", "2 Dec 2026"), at=T1).items_seen == 0


def test_change_outside_the_region_and_in_scripts_and_whitespace_emits_nothing(rt):
    hrun(rt, PAGE, at=T0)
    noisy = PAGE.replace("(c) 2026", "(c) 2027").replace("var t=1;", "var t=2;").replace("<h1>Terms</h1>", "<h1>  Terms </h1>\n\n")
    assert hrun(rt, noisy, at=T1).items_seen == 0


def test_flipping_back_to_an_earlier_version_is_a_new_event_not_a_duplicate(rt):
    hrun(rt, PAGE, at=T0)
    changed = PAGE.replace("arbitration", "mediation")
    hrun(rt, changed, at=T1)
    hrun(rt, PAGE, at=T2)
    assert len(rt.events("demo-terms")) == 2


def test_event_item_exposes_hashes_and_normalised_text_to_the_rules():
    src = ContentHashSource(lambda: PAGE.replace("arbitration", "mediation"), HASH_OBS, account="web", observed_at=T1)
    base = ContentHashSource(lambda: PAGE, HASH_OBS, account="web", observed_at=T0)
    _, cur = base.fetch(None)
    items, _ = src.fetch(cur)
    (item,) = list(items)
    assert item.fields["changed"] is True
    assert item.fields["hash"] != item.fields["previous_hash"]
    assert "mediation" in item.fields["text"] and "menu" not in item.fields["text"] and "var t" not in item.fields["text"]


PRICE_OBS = {"method": "content_hash", "url_template": "https://x/p", "region_regex": r"(?s)<div id=\"p\">(.*?)</div>",
             "number": {"regex": r"Price:\s*\$([0-9][0-9,]*(?:\.[0-9]+)?)", "group": 1}}


def price(v):
    return f'<div id="p">Price: ${v}</div><div>noise {v}</div>'


def price_trigger(rule):
    return {"id": "demo-price", "source": "web", "observe": PRICE_OBS,
            "match": {"version": 1, "rules": rule}, "event": {"type": "web.price", "summary": "Price {number}"}}


def test_extracted_number_threshold_fires_only_when_crossed(rt):
    trig = price_trigger({"all": [{"field": "changed", "op": "equals", "value": True}, {"field": "number", "op": "lt", "value": 100}]})
    hrun(rt, price("129.99"), trigger=trig, at=T0)
    not_yet = hrun(rt, price("109.00"), trigger=trig, at=T1)
    crossed = hrun(rt, price("89.50"), trigger=trig, at=T2)
    assert (not_yet.emitted, crossed.emitted) == (0, 1)
    assert rt.events("demo-price")[0]["fields"]["summary"] == "Price 89.5"


def test_number_parsing_handles_thousands_separators_and_exposes_delta():
    base = ContentHashSource(lambda: price("1,299.00"), PRICE_OBS, account="web", observed_at=T0)
    _, cur = base.fetch(None)
    items, _ = ContentHashSource(lambda: price("1,199.50"), PRICE_OBS, account="web", observed_at=T1).fetch(cur)
    (item,) = list(items)
    assert (item.fields["number"], item.fields["previous_number"]) == (1199.5, 1299.0)
    assert item.fields["number_delta"] == -99.5
    assert item.fields["number_delta_pct"] == -7.66


def test_page_without_the_number_gives_none_and_a_number_rule_does_not_match(rt):
    trig = price_trigger({"all": [{"field": "changed", "op": "equals", "value": True}, {"field": "number", "op": "lt", "value": 100}]})
    hrun(rt, price("129.99"), trigger=trig, at=T0)
    rep = hrun(rt, '<div id="p">Sold out</div>', trigger=trig, at=T1)
    assert (rep.items_seen, rep.emitted) == (1, 0)


def test_region_regex_that_stops_matching_is_a_source_error_not_a_content_change(rt):
    hrun(rt, PAGE, at=T0)
    before = rt.cursor("demo-terms")
    rep = hrun(rt, "<html><body>New layout without main</body></html>", at=T1)
    assert rep.error is not None and "region" in rep.error
    assert rt.cursor("demo-terms") == before
