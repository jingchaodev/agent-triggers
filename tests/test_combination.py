"""Seam 4 (pure): combination triggers over stored Events — A and B within a window; A and not B."""
from triggerkit.combine import evaluate_combination


def ev(type_, id_, time, **fields):
    return {"source": "email", "account": "acct", "type": type_, "id": id_, "time": time, "fields": fields, "raw_ref": None}


AND = {
    "id": "flight-change-calendar-conflict", "source": "derived",
    "observe": {"method": "combination", "mode": "a_and_b", "within": "P1D",
                "a": {"event_type": "travel.flight_changed"}, "b": {"event_type": "calendar.event_scheduled"},
                "correlate": {"a": "departure_date", "b": "date"}},
    "event": {"type": "travel.flight_change_conflict", "summary": "{a_flight} moved; calendar has {b_title} on {correlation}"},
}


def test_a_and_b_fires_when_both_correlate_inside_the_window_and_carries_both_sides():
    events = [ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z", departure_date="2026-12-10", flight="XY12"),
              ev("calendar.event_scheduled", "c1", "2026-12-01T20:00:00Z", date="2026-12-10", title="Offsite")]
    (out,) = evaluate_combination(AND, events, now="2026-12-02T00:00:00Z")
    assert out["id"] == "combo:flight-change-calendar-conflict:f1:c1"
    assert out["type"] == "travel.flight_change_conflict"
    assert out["time"] == "2026-12-01T20:00:00Z"  # when the condition became true: the later event
    assert out["fields"]["correlation"] == "2026-12-10"
    assert (out["fields"]["a_flight"], out["fields"]["b_title"]) == ("XY12", "Offsite")
    assert (out["fields"]["a_id"], out["fields"]["b_id"]) == ("f1", "c1")


def test_a_and_b_outside_the_window_or_with_other_correlation_does_not_fire():
    far = [ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z", departure_date="2026-12-10"),
           ev("calendar.event_scheduled", "c1", "2026-12-03T10:00:01Z", date="2026-12-10")]
    other = [ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z", departure_date="2026-12-10"),
             ev("calendar.event_scheduled", "c1", "2026-12-01T11:00:00Z", date="2026-12-11")]
    assert evaluate_combination(AND, far, now="2026-12-09T00:00:00Z") == []
    assert evaluate_combination(AND, other, now="2026-12-09T00:00:00Z") == []


def test_order_any_accepts_b_before_a_but_a_first_does_not():
    events = [ev("calendar.event_scheduled", "c1", "2026-12-01T08:00:00Z", date="D"),
              ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z", departure_date="D")]
    assert len(evaluate_combination(AND, events, now="2026-12-02T00:00:00Z")) == 1
    strict = {**AND, "observe": {**AND["observe"], "order": "a_first"}}
    assert evaluate_combination(strict, events, now="2026-12-02T00:00:00Z") == []


def test_only_the_earliest_matching_b_pairs_with_each_a_and_ids_are_stable():
    events = [ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z", departure_date="D"),
              ev("calendar.event_scheduled", "c2", "2026-12-01T12:00:00Z", date="D"),
              ev("calendar.event_scheduled", "c1", "2026-12-01T11:00:00Z", date="D")]
    a = evaluate_combination(AND, events, now="2026-12-02T00:00:00Z")
    b = evaluate_combination(AND, list(reversed(events)), now="2026-12-05T00:00:00Z")
    assert [x["id"] for x in a] == [x["id"] for x in b] == ["combo:flight-change-calendar-conflict:f1:c1"]


def test_where_filters_each_side_and_a_missing_correlation_value_never_correlates():
    t = {**AND, "observe": {**AND["observe"], "b": {"event_type": "calendar.event_scheduled",
                                                    "where": {"field": "busy", "op": "equals", "value": True}}}}
    free = [ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z", departure_date="D"),
            ev("calendar.event_scheduled", "c1", "2026-12-01T11:00:00Z", date="D", busy=False)]
    busy = [free[0], ev("calendar.event_scheduled", "c1", "2026-12-01T11:00:00Z", date="D", busy=True)]
    nodate = [ev("travel.flight_changed", "f1", "2026-12-01T10:00:00Z"), ev("calendar.event_scheduled", "c1", "2026-12-01T11:00:00Z")]
    assert evaluate_combination(t, free, now="2026-12-02T00:00:00Z") == []
    assert len(evaluate_combination(t, busy, now="2026-12-02T00:00:00Z")) == 1
    assert evaluate_combination(AND, nodate, now="2026-12-02T00:00:00Z") == []


NOT = {
    "id": "payment-failed-not-recovered", "source": "derived",
    "observe": {"method": "combination", "mode": "a_and_not_b", "within": "P3D",
                "a": {"event_type": "billing.payment_failed"}, "b": {"event_type": "billing.payment_succeeded"},
                "correlate_on": "vendor"},
    "event": {"type": "billing.payment_unrecovered", "summary": "{vendor} payment still failing after 3 days"},
}


def test_a_and_not_b_fires_after_the_window_when_no_b_arrived():
    events = [ev("billing.payment_failed", "p1", "2026-12-01T09:00:00Z", vendor="Acme")]
    (out,) = evaluate_combination(NOT, events, now="2026-12-04T09:00:01Z")
    assert out["id"] == "combo:payment-failed-not-recovered:p1"
    assert out["fields"]["vendor"] == "Acme" and out["fields"]["a_id"] == "p1"
    assert evaluate_combination(NOT, events, now="2026-12-04T08:59:59Z") == []


def test_b_for_the_same_correlation_inside_the_window_cancels_it():
    events = [ev("billing.payment_failed", "p1", "2026-12-01T09:00:00Z", vendor="Acme"),
              ev("billing.payment_succeeded", "s1", "2026-12-02T09:00:00Z", vendor="Acme")]
    assert evaluate_combination(NOT, events, now="2026-12-10T00:00:00Z") == []


def test_b_for_another_vendor_or_before_a_or_after_the_window_does_not_cancel():
    a = ev("billing.payment_failed", "p1", "2026-12-01T09:00:00Z", vendor="Acme")
    for b in (ev("billing.payment_succeeded", "s", "2026-12-02T09:00:00Z", vendor="Other"),
              ev("billing.payment_succeeded", "s", "2026-11-30T09:00:00Z", vendor="Acme"),
              ev("billing.payment_succeeded", "s", "2026-12-04T09:00:01Z", vendor="Acme")):
        assert len(evaluate_combination(NOT, [a, b], now="2026-12-10T00:00:00Z")) == 1


def test_unknown_mode_is_rejected():
    import pytest
    bad = {**NOT, "observe": {**NOT["observe"], "mode": "xor"}}
    with pytest.raises(ValueError):
        evaluate_combination(bad, [], now="2026-12-10T00:00:00Z")
