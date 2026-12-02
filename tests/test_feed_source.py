"""Seam 2 (Runtime) plus the Source contract, for whole RSS/Atom feeds supplied by a local file or an injected fetch."""
import pytest
from triggerkit.runtime import Runtime
from triggerkit.sources import FeedSource, FeedFileSource, parse_feed

NOW = "2026-12-02T12:00:00Z"

RSS = """<?xml version="1.0"?>
<rss version="2.0"><channel><title>Demo status</title>
<item><title>Older incident</title><link>https://status.example.com/i/1</link><guid>inc-1</guid>
 <pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate><description>Investigating the API</description>
 <category>api</category></item>
<item><title>Newer incident</title><link>https://status.example.com/i/2</link><guid>inc-2</guid>
 <pubDate>Tue, 01 Dec 2026 10:00:00 GMT</pubDate><description>Identified</description></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Advisories</title>
<entry><id>tag:example.com,2026:adv-1</id><title>ADV-1: parser overflow</title>
 <link rel="alternate" href="https://example.com/adv/1"/><updated>2026-12-01T08:30:00Z</updated>
 <content type="html">Severity: High. Fixed in 1.2.3</content></entry>
<entry><id>tag:example.com,2026:adv-2</id><title>ADV-2: minor leak</title>
 <link href="https://example.com/adv/2"/><published>2026-12-01T09:00:00Z</published>
 <summary>Severity: Low</summary></entry>
<entry><id>tag:example.com,2026:adv-3</id><title>No date at all</title>
 <link href="https://example.com/adv/3"/><summary>Severity: High</summary></entry>
</feed>"""

TRIGGER = {
    "id": "demo-feed", "source": "statuspage", "observe": {"method": "feed_item", "url_template": "https://x/feed"},
    "match": {"version": 1, "rules": {"field": "title", "op": "icontains", "value": "incident"}},
    "event": {"type": "demo.incident", "summary": "{title}"},
}


def test_rss_feed_yields_one_item_per_entry_with_normalised_fields():
    items = parse_feed(RSS, fallback_time=NOW)
    assert [i.id for i in items] == ["inc-1", "inc-2"]
    assert items[0].time == "2026-11-30T10:00:00Z"
    assert items[0].fields["title"] == "Older incident"
    assert items[0].fields["summary"] == "Investigating the API"
    assert items[0].fields["categories"] == ["api"]


def test_atom_feed_reads_href_links_content_updated_and_ids():
    items = parse_feed(ATOM, fallback_time=NOW)
    assert [i.id for i in items] == ["tag:example.com,2026:adv-1", "tag:example.com,2026:adv-2", "tag:example.com,2026:adv-3"]
    assert items[0].fields["link"] == "https://example.com/adv/1"
    assert items[0].fields["summary"] == "Severity: High. Fixed in 1.2.3"
    assert items[0].time == "2026-12-01T08:30:00Z"
    assert items[1].time == "2026-12-01T09:00:00Z"  # published, when updated is absent


def test_entry_with_no_date_gets_the_observation_time():
    assert parse_feed(ATOM, fallback_time=NOW)[2].time == NOW


def test_fetch_returns_oldest_first_and_only_items_newer_than_the_cursor():
    src = FeedSource(lambda: RSS, account="feed", observed_at=NOW)
    items, cursor = src.fetch(None)
    assert [i.id for i in items] == ["inc-1", "inc-2"]
    assert cursor == "2026-12-01T10:00:00Z|inc-2"
    items2, cursor2 = src.fetch(cursor)
    assert list(items2) == [] and cursor2 == cursor


def test_runtime_emits_once_then_only_for_new_entries(tmp_path):
    state = {"text": RSS}
    src = FeedSource(lambda: state["text"], account="feed", observed_at=NOW)
    rt = Runtime(tmp_path / "s.sqlite")

    first = rt.run_once(TRIGGER, src, now=NOW)
    again = rt.run_once(TRIGGER, src, now=NOW)
    state["text"] = RSS.replace("</channel>", '<item><title>Third incident</title><guid>inc-3</guid>'
                                '<pubDate>Wed, 02 Dec 2026 09:00:00 GMT</pubDate></item></channel>')
    third = rt.run_once(TRIGGER, src, now=NOW)

    assert (first.emitted, again.emitted, third.emitted) == (2, 0, 1)
    assert [e["id"] for e in rt.events("demo-feed")] == ["inc-1", "inc-2", "inc-3"]


def test_malformed_feed_is_a_reported_source_error_and_commits_nothing(tmp_path):
    rt = Runtime(tmp_path / "s.sqlite")
    report = rt.run_once(TRIGGER, FeedSource(lambda: "<rss><channel><item>", account="feed", observed_at=NOW), now=NOW)
    assert report.error is not None and "feed" in report.error.lower()
    assert rt.events("demo-feed") == [] and rt.cursor("demo-feed") is None


def test_feed_file_source_reads_a_local_file(tmp_path):
    f = tmp_path / "feed.xml"
    f.write_text(ATOM)
    items, _ = FeedFileSource(f, account="feed", observed_at=NOW).fetch(None)
    assert len(list(items)) == 3


def test_atom_category_term_attribute_is_read():
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>x1</id><title>t</title>'
            '<published>2026-12-01T00:00:00Z</published><category term="NPM"/><category term="Rust"/></entry></feed>')
    assert parse_feed(feed, fallback_time=NOW)[0].fields["categories"] == ["NPM", "Rust"]


def test_entry_time_is_publication_not_last_update_when_both_are_present():
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>x1</id><title>t</title>'
            '<updated>2026-12-02T00:00:00Z</updated><published>2026-03-01T00:00:00Z</published></entry></feed>')
    assert parse_feed(feed, fallback_time=NOW)[0].time == "2026-03-01T00:00:00Z"


def test_entry_without_link_element_keeps_an_empty_link_and_the_id():
    feed = '<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>tag:x,2008:A-1</id><title>t</title></entry></feed>'
    (item,) = parse_feed(feed, fallback_time=NOW)
    assert (item.id, item.fields["link"]) == ("tag:x,2008:A-1", "")


def test_baseline_first_run_records_the_feed_position_and_emits_nothing_old(tmp_path):
    state = {"text": RSS}
    src = FeedSource(lambda: state["text"], account="feed", observed_at=NOW, baseline_first_run=True)
    rt = Runtime(tmp_path / "s.sqlite")
    first = rt.run_once(TRIGGER, src, now=NOW)
    state["text"] = RSS.replace("</channel>", '<item><title>Fresh incident</title><guid>inc-9</guid>'
                                '<pubDate>Wed, 02 Dec 2026 09:00:00 GMT</pubDate></item></channel>')
    second = rt.run_once(TRIGGER, src, now=NOW)
    assert (first.items_seen, first.emitted, second.emitted) == (0, 0, 1)
    assert [e["id"] for e in rt.events("demo-feed")] == ["inc-9"]
