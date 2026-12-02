"""Seam 4 (pure): heartbeat absence — 'the thing that should happen every N did not'."""
from triggerkit.absence import evaluate_absence

TRIGGER = {
    "id": "backup-success-missing", "source": "derived",
    "observe": {"method": "absence", "mode": "heartbeat", "expect_event_type": "backup.succeeded",
                "every": "P1D", "grace": "PT6H"},
    "event": {"type": "backup.overdue", "summary": "No backup success since {last_seen}"},
}


def ok(id_, time):
    return {"source": "email", "account": "a", "type": "backup.succeeded", "id": id_, "time": time, "fields": {}, "raw_ref": None}


def test_fires_when_latest_success_is_older_than_every_plus_grace():
    fired = evaluate_absence(TRIGGER, [ok("b1", "2026-12-01T02:00:00Z")], now="2026-12-02T08:00:01Z")
    assert len(fired) == 1
    assert fired[0]["type"] == "backup.overdue"
    assert fired[0]["fields"]["last_seen"] == "2026-12-01T02:00:00Z"
    assert fired[0]["id"] == "absence:backup-success-missing:since:2026-12-01T02:00:00Z"


def test_quiet_inside_the_grace_period():
    assert evaluate_absence(TRIGGER, [ok("b1", "2026-12-01T02:00:00Z")], now="2026-12-02T07:59:59Z") == []


def test_only_the_latest_success_counts():
    events = [ok("b1", "2026-11-20T02:00:00Z"), ok("b2", "2026-12-02T02:00:00Z")]
    assert evaluate_absence(TRIGGER, events, now="2026-12-02T12:00:00Z") == []


def test_same_lapse_has_the_same_id_so_it_fires_once_and_a_new_lapse_fires_again():
    events = [ok("b1", "2026-12-01T02:00:00Z")]
    a = evaluate_absence(TRIGGER, events, now="2026-12-03T00:00:00Z")
    b = evaluate_absence(TRIGGER, events, now="2026-12-09T00:00:00Z")
    assert a[0]["id"] == b[0]["id"]
    later = evaluate_absence(TRIGGER, events + [ok("b2", "2026-12-10T02:00:00Z")], now="2026-12-12T00:00:00Z")
    assert later[0]["id"] != a[0]["id"]


def test_never_seen_a_success_uses_since_as_the_reference():
    assert evaluate_absence(TRIGGER, [], now="2026-12-03T00:00:00Z", since="2026-12-02T00:00:00Z") == []  # 24h < 30h
    fired = evaluate_absence(TRIGGER, [], now="2026-12-03T06:00:01Z", since="2026-12-02T00:00:00Z")
    assert len(fired) == 1 and fired[0]["fields"]["last_seen"] == "never"
    assert fired[0]["id"] == "absence:backup-success-missing:since:2026-12-02T00:00:00Z"


def test_with_no_events_and_no_since_there_is_no_reference_and_nothing_fires():
    assert evaluate_absence(TRIGGER, [], now="2030-01-01T00:00:00Z") == []


def test_grace_defaults_to_zero():
    t = {**TRIGGER, "observe": {k: v for k, v in TRIGGER["observe"].items() if k != "grace"}}
    assert len(evaluate_absence(t, [ok("b1", "2026-12-01T00:00:00Z")], now="2026-12-02T00:00:00Z")) == 1
