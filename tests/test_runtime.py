"""Seam 2: Runtime.run_once and its inspection methods. Sources are real folder adapter or in-memory fakes."""
import copy
import pytest
from triggerkit.runtime import Runtime
from triggerkit.sources import EmlFolderSource
from triggerkit.items import Item
from tests.helpers import BASE, eml

NOW = "2026-12-02T12:00:00Z"


def write(folder, name, text):
    (folder / name).write_text(text)


@pytest.fixture
def mailbox(tmp_path):
    box = tmp_path / "mailbox"
    box.mkdir()
    write(box, "a.eml", eml("Interview for Staff Engineer: pick a time", mid="a@mail.example.com", date="Mon, 30 Nov 2026 09:00:00 -0800"))
    write(box, "b.eml", eml("Ten jobs you may like this week", mid="b@mail.example.com", date="Mon, 30 Nov 2026 10:00:00 -0800"))
    return box


@pytest.fixture
def rt(tmp_path):
    return Runtime(tmp_path / "state.sqlite")


def test_matching_mail_becomes_one_event_with_the_fixed_envelope(rt, mailbox):
    report = rt.run_once(BASE, EmlFolderSource(mailbox, account="me@example.com"), now=NOW)

    assert (report.items_seen, report.emitted) == (2, 1)
    (event,) = rt.events(BASE["id"])
    assert event == {
        "source": "email", "account": "me@example.com", "type": "recruiting.interview_invite",
        "id": "a@mail.example.com", "time": "2026-11-30T17:00:00Z",
        "fields": {"role": "Staff Engineer", "summary": "Interview: Interview for Staff Engineer: pick a time"},
        "raw_ref": "a.eml",
    }


def test_second_run_over_the_same_mailbox_emits_nothing(rt, mailbox):
    src = EmlFolderSource(mailbox, account="me@example.com")
    rt.run_once(BASE, src, now=NOW)

    second = rt.run_once(BASE, src, now=NOW)

    assert (second.items_seen, second.emitted) == (0, 0)
    assert len(rt.events(BASE["id"])) == 1


def test_new_mail_after_a_run_emits_exactly_one_new_event(rt, mailbox):
    src = EmlFolderSource(mailbox, account="me@example.com")
    rt.run_once(BASE, src, now=NOW)
    write(mailbox, "c.eml", eml("Interview for Platform Lead: availability?", mid="c@mail.example.com", date="Tue, 01 Dec 2026 09:00:00 -0800"))

    third = rt.run_once(BASE, src, now=NOW)

    assert third.emitted == 1
    assert [e["id"] for e in rt.events(BASE["id"])] == ["a@mail.example.com", "c@mail.example.com"]


def test_resetting_the_cursor_replays_items_but_dedupe_prevents_duplicate_events(rt, mailbox):
    src = EmlFolderSource(mailbox, account="me@example.com")
    rt.run_once(BASE, src, now=NOW)
    rt.reset_cursor(BASE["id"])

    replay = rt.run_once(BASE, src, now=NOW)

    assert (replay.items_seen, replay.emitted, replay.duplicates) == (2, 0, 1)
    assert len(rt.events(BASE["id"])) == 1


def test_each_new_event_gets_one_pending_outbox_row(rt, mailbox):
    rt.run_once(BASE, EmlFolderSource(mailbox, account="me@example.com"), now=NOW)

    rows = rt.outbox(BASE["id"])

    assert [(r["event_id"], r["status"]) for r in rows] == [("a@mail.example.com", "pending")]


class ExplodingSource:
    """Yields one good Item, then dies: models a mailbox API failing mid-page."""
    account = "me@example.com"

    def fetch(self, cursor):
        def gen():
            yield Item("x1", "2026-12-01T00:00:00Z", {"subject": "Interview for Staff Engineer", "from_domain": "mail.example.com"})
            raise ConnectionError("mailbox API reset")
        return gen(), None


def test_source_failing_midway_commits_nothing_and_leaves_the_cursor_alone(rt, mailbox):
    failed = rt.run_once(BASE, ExplodingSource(), now=NOW)

    assert failed.error is not None and "mailbox API reset" in failed.error
    assert rt.events(BASE["id"]) == []
    assert rt.cursor(BASE["id"]) is None
    healthy = rt.run_once(BASE, EmlFolderSource(mailbox, account="me@example.com"), now=NOW)
    assert healthy.emitted == 1


class FakeSource:
    account = "me@example.com"

    def __init__(self, items):
        self.items = items

    def fetch(self, cursor):
        done = [i for i in self.items if cursor is None or (i.time, i.id) > tuple(cursor.split("|", 1))]
        return iter(done), (f"{done[-1].time}|{done[-1].id}" if done else cursor)


def test_item_that_cannot_be_evaluated_is_recorded_and_does_not_block_the_rest(rt):
    trigger = copy.deepcopy(BASE)
    trigger["match"]["rules"] = {"field": "size", "op": "gt", "value": 10}
    items = [Item("i1", "2026-12-01T00:00:00Z", {"from_domain": "mail.example.com", "size": "not-a-number"}),
             Item("i2", "2026-12-01T01:00:00Z", {"from_domain": "mail.example.com", "size": "50"})]

    report = rt.run_once(trigger, FakeSource(items), now=NOW)

    assert report.emitted == 1
    assert [e["id"] for e in rt.events(trigger["id"])] == ["i2"]
    assert len(report.item_errors) == 1 and report.item_errors[0][0] == "i1"
    assert rt.cursor(trigger["id"]) == "2026-12-01T01:00:00Z|i2"


def test_two_triggers_matching_the_same_message_each_emit_their_own_event(rt, mailbox):
    other = copy.deepcopy(BASE)
    other["id"] = "demo-any-mail"
    other["event"] = {"type": "mail.any", "summary": "Mail: {subject}"}
    other["match"] = {"version": 1, "rules": {"field": "subject", "op": "exists"}}
    src = EmlFolderSource(mailbox, account="me@example.com")

    rt.run_once(BASE, src, now=NOW)
    rt.run_once(other, src, now=NOW)

    assert len(rt.events(BASE["id"])) == 1
    assert len(rt.events("demo-any-mail")) == 2
