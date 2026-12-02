"""Seam 4: absence evaluation over a list of Events."""
from triggerkit.absence import evaluate_absence

TRIGGER = {
    "id": "order-not-shipped",
    "source": "derived",
    "observe": {"method": "absence", "anchor_event_type": "order.confirmed",
                "expect_event_type": "order.shipped", "correlate_on": "order_id", "within": "P3D"},
    "event": {"type": "order.shipment_overdue", "summary": "Order {order_id} not shipped"},
}


def ev(type_, id_, time, order_id):
    return {"source": "email", "account": "me@example.com", "type": type_, "id": id_,
            "time": time, "fields": {"order_id": order_id}, "raw_ref": None}


def test_anchor_without_followup_after_window_fires_once_with_correlation_value():
    events = [ev("order.confirmed", "c1", "2026-11-26T09:00:00Z", "A1")]

    fired = evaluate_absence(TRIGGER, events, now="2026-11-29T09:00:01Z")

    assert len(fired) == 1
    assert fired[0]["type"] == "order.shipment_overdue"
    assert fired[0]["id"] == "absence:order-not-shipped:c1"
    assert fired[0]["fields"]["order_id"] == "A1"


def test_nothing_fires_before_the_window_has_elapsed():
    events = [ev("order.confirmed", "c1", "2026-11-26T09:00:00Z", "A1")]
    assert evaluate_absence(TRIGGER, events, now="2026-11-29T08:59:59Z") == []


def test_followup_for_the_same_order_cancels_it():
    events = [ev("order.confirmed", "c1", "2026-11-26T09:00:00Z", "A1"),
              ev("order.shipped", "s1", "2026-11-27T09:00:00Z", "A1")]
    assert evaluate_absence(TRIGGER, events, now="2026-12-01T09:00:00Z") == []


def test_followup_for_a_different_order_does_not_cancel():
    events = [ev("order.confirmed", "c1", "2026-11-26T09:00:00Z", "A1"),
              ev("order.shipped", "s2", "2026-11-27T09:00:00Z", "B2")]
    assert len(evaluate_absence(TRIGGER, events, now="2026-12-01T09:00:00Z")) == 1


def test_two_overdue_orders_fire_two_distinct_events_in_order():
    events = [ev("order.confirmed", "c1", "2026-11-20T09:00:00Z", "A1"),
              ev("order.confirmed", "c2", "2026-11-21T09:00:00Z", "A2")]
    fired = evaluate_absence(TRIGGER, events, now="2026-12-01T09:00:00Z")
    assert [f["id"] for f in fired] == ["absence:order-not-shipped:c1", "absence:order-not-shipped:c2"]


def test_sample_tester_runs_absence_triggers_over_timeline_samples(tmp_path):
    import json
    from tools.sample_tester import check_path
    from tests.helpers import make_trigger
    spec = {
        "spec_version": 1, "id": "order-not-shipped", "title": "Order not shipped", "description": "Fires when no shipment follows an order.",
        "source": "derived", "observe": TRIGGER["observe"], "event": TRIGGER["event"],
        "action": {"kind": "notify", "read_only": True},
        "samples": {"items": [
            {"file": "positive/p1.json", "expect": "match", "provenance": "synthetic", "why": "no ship after 4 days", "fields": {"order_id": "A1"}},
            {"file": "negative/n1.json", "expect": "no_match", "provenance": "synthetic", "why": "shipped on day 1"}]},
        "verification": {"status": "draft", "last_verified": None, "verifier": None, "evidence": ["synthetic_samples"], "known_failures": []},
    }
    files = {
        "positive/p1.json": json.dumps({"now": "2026-12-01T09:00:00Z", "events": [ev("order.confirmed", "c1", "2026-11-26T09:00:00Z", "A1")]}),
        "negative/n1.json": json.dumps({"now": "2026-12-01T09:00:00Z", "events": [
            ev("order.confirmed", "c1", "2026-11-26T09:00:00Z", "A1"), ev("order.shipped", "s1", "2026-11-27T09:00:00Z", "A1")]}),
    }

    (report,) = check_path(make_trigger(tmp_path, spec, files, source_dir="derived"))

    assert report.problems == []
