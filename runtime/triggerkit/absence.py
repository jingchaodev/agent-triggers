"""Absence evaluation: pure function over Events. Interface: evaluate_absence(trigger, events, now)."""
from __future__ import annotations
from datetime import datetime, timezone
from .durations import parse_duration


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


class _Fields(dict):
    def __missing__(self, key):
        return "?"


def evaluate_absence(trigger: dict, events: list[dict], now: str) -> list[dict]:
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
