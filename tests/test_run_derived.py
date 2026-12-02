"""Seam 2: Runtime.run_derived evaluates absence/combination triggers over Events other triggers emitted."""
import pytest
from triggerkit.items import Item
from triggerkit.runtime import Runtime

ANCHOR = {"id": "app-no-response", "source": "derived",
          "observe": {"method": "absence", "anchor_event_type": "job.applied", "expect_event_type": "job.response",
                      "correlate_on": "company", "within": "P14D"},
          "event": {"type": "job.no_response", "summary": "No reply from {company}"}}
BEAT = {"id": "backup-missing", "source": "derived",
        "observe": {"method": "absence", "mode": "heartbeat", "expect_event_type": "backup.ok", "every": "P1D"},
        "event": {"type": "backup.overdue", "summary": "No backup since {last_seen}"}}
COMBO = {"id": "payment-unrecovered", "source": "derived",
         "observe": {"method": "combination", "mode": "a_and_not_b", "within": "P3D", "correlate_on": "vendor",
                     "a": {"event_type": "billing.failed"}, "b": {"event_type": "billing.ok"}},
         "event": {"type": "billing.unrecovered", "summary": "{vendor} still failing"}}


class ListSource:
    account = "acct"

    def __init__(self, *items):
        self.items = list(items)

    def fetch(self, cursor):
        return iter(self.items), "x"


def upstream(type_, id_, time, **fields):
    trig = {"id": f"up-{type_}", "source": "email", "observe": {"method": "email_message"},
            "match": {"version": 1, "rules": {"field": "k", "op": "exists"}}, "event": {"type": type_, "summary": "s", "fields": ["company", "vendor"]}}
    return trig, ListSource(Item(id=id_, time=time, fields={"k": 1, **fields}))


@pytest.fixture
def rt(tmp_path):
    return Runtime(tmp_path / "s.sqlite")


def feed(rt, type_, id_, time, **fields):
    trig, src = upstream(type_, id_, time, **fields)
    rt.run_once(trig, src, now=time)


def test_absence_fires_once_through_the_outbox_and_is_idempotent(rt):
    feed(rt, "job.applied", "a1", "2026-11-01T10:00:00Z", company="Acme")
    assert rt.run_derived(ANCHOR, now="2026-11-10T00:00:00Z").emitted == 0
    first = rt.run_derived(ANCHOR, now="2026-11-16T00:00:00Z")
    again = rt.run_derived(ANCHOR, now="2026-11-17T00:00:00Z")
    assert (first.emitted, again.emitted, again.duplicates) == (1, 0, 1)
    assert [o["status"] for o in rt.outbox("app-no-response")] == ["pending"]
    assert rt.events("app-no-response")[0]["fields"]["company"] == "Acme"


def test_a_late_followup_does_not_retract_an_event_already_emitted(rt):
    feed(rt, "job.applied", "a1", "2026-11-01T10:00:00Z", company="Acme")
    rt.run_derived(ANCHOR, now="2026-11-16T00:00:00Z")
    feed(rt, "job.response", "r1", "2026-11-20T10:00:00Z", company="Acme")
    rt.run_derived(ANCHOR, now="2026-11-21T00:00:00Z")
    assert len(rt.events("app-no-response")) == 1


def test_a_derived_trigger_never_reads_its_own_events(rt):
    feed(rt, "job.applied", "a1", "2026-11-01T10:00:00Z", company="Acme")
    rt.run_derived(ANCHOR, now="2026-11-16T00:00:00Z")
    rt.run_derived(ANCHOR, now="2026-11-30T00:00:00Z")
    assert len(rt.events("app-no-response")) == 1


def test_heartbeat_starts_counting_at_its_first_run_when_nothing_was_ever_seen(rt):
    assert rt.run_derived(BEAT, now="2026-12-01T00:00:00Z").emitted == 0   # first run: start recorded
    assert rt.run_derived(BEAT, now="2026-12-01T23:00:00Z").emitted == 0
    assert rt.run_derived(BEAT, now="2026-12-02T00:00:01Z").emitted == 1
    assert rt.run_derived(BEAT, now="2026-12-05T00:00:00Z").emitted == 0   # same lapse, already reported


def test_heartbeat_is_satisfied_by_expected_events_and_fires_again_on_the_next_lapse(rt):
    rt.run_derived(BEAT, now="2026-12-01T00:00:00Z")
    feed(rt, "backup.ok", "b1", "2026-12-01T20:00:00Z")
    assert rt.run_derived(BEAT, now="2026-12-02T12:00:00Z").emitted == 0
    assert rt.run_derived(BEAT, now="2026-12-02T20:00:01Z").emitted == 1


def test_combination_runs_through_the_same_path(rt):
    feed(rt, "billing.failed", "p1", "2026-12-01T09:00:00Z", vendor="Acme")
    feed(rt, "billing.failed", "p2", "2026-12-01T09:00:00Z", vendor="Other")
    feed(rt, "billing.ok", "s1", "2026-12-02T09:00:00Z", vendor="Other")
    rep = rt.run_derived(COMBO, now="2026-12-05T00:00:00Z")
    assert rep.emitted == 1
    assert rt.events("payment-unrecovered")[0]["fields"]["summary"] == "Acme still failing"


def test_run_derived_rejects_a_trigger_that_is_not_derived(rt):
    with pytest.raises(ValueError):
        rt.run_derived({"id": "x", "source": "email", "observe": {"method": "email_message"}, "event": {"type": "t", "summary": "s"}}, now="2026-12-01T00:00:00Z")
