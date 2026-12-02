"""Absence evaluation: pure function over Events. Interface: evaluate_absence(trigger, events, now, since=None).

Two modes (observe.mode):
  anchor    (default) an anchor event with no follow-up inside `within`  ("order confirmed, never shipped")
  heartbeat the expected event has not been seen for `every` + `grace`    ("daily backup mail stopped")
"""
from __future__ import annotations
from datetime import datetime, timezone
from .durations import parse_duration


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def evaluate_absence(trigger: dict, events: list[dict], now: str, since: str | None = None) -> list[dict]:
    mode = trigger["observe"].get("mode", "anchor")
    if mode == "anchor":
        return _anchor(trigger, events, now)
    if mode == "heartbeat":
        return _heartbeat(trigger, events, now, since)
    raise ValueError(f"unknown absence mode {mode!r}")


def _anchor(trigger: dict, events: list[dict], now: str) -> list[dict]:
    obs = trigger["observe"]
    window = parse_duration(obs["within"])
    key = obs["correlate_on"]
    now_t = _t(now)
    followups = {(e["fields"].get(key), _t(e["time"])) for e in events if e["type"] == obs["expect_event_type"]}
    fired = []
    for a in sorted((e for e in events if e["type"] == obs["anchor_event_type"]), key=lambda e: (e["time"], e["id"])):
        a_t, corr = _t(a["time"]), a["fields"].get(key)
        if now_t < a_t + window:
            continue
        if any(c == corr and t >= a_t for c, t in followups):
            continue
        fields = {key: corr, "anchor_id": a["id"], "anchor_time": a["time"]}
        fired.append({
            "source": trigger["source"], "account": a.get("account"),
            "type": trigger["event"]["type"], "id": f"absence:{trigger['id']}:{a['id']}",
            "time": now, "fields": fields, "raw_ref": a["id"],
        })
    return fired


def _heartbeat(trigger: dict, events: list[dict], now: str, since: str | None) -> list[dict]:
    obs = trigger["observe"]
    deadline_after = parse_duration(obs["every"]) + parse_duration(obs.get("grace", "PT0S"))
    seen = sorted((e for e in events if e["type"] == obs["expect_event_type"]), key=lambda e: (e["time"], e["id"]))
    reference = seen[-1]["time"] if seen else since
    if reference is None or _t(now) < _t(reference) + deadline_after:
        return []
    return [{
        "source": trigger["source"], "account": seen[-1].get("account") if seen else None,
        "type": trigger["event"]["type"], "id": f"absence:{trigger['id']}:since:{reference}",
        "time": now, "fields": {"last_seen": reference if seen else "never", "since": reference},
        "raw_ref": seen[-1]["id"] if seen else None,
    }]
