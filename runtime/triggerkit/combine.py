"""Combination triggers: pure function over stored Events. Interface: evaluate_combination(trigger, events, now).

observe.mode
  a_and_b      an A and a B with the same correlation value within `within` of each other
               (observe.order: "any" (default) or "a_first")
  a_and_not_b  an A with no B for the same correlation value in [A, A + within], evaluated once the window has elapsed

A Combination is derived from Events other triggers already emitted; it never reads a mailbox or a page.
Events without a correlation value never correlate (an A without one can only ever be unanswered).
"""
from __future__ import annotations
from datetime import datetime, timezone
from .durations import parse_duration
from .match import eval_rule


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def _side(events: list[dict], spec: dict) -> list[dict]:
    where = spec.get("where")
    picked = [e for e in events if e["type"] == spec["event_type"] and eval_rule(where, e["fields"])]
    return sorted(picked, key=lambda e: (e["time"], e["id"]))


def _keys(obs: dict) -> tuple[str, str]:
    if "correlate" in obs:
        return obs["correlate"]["a"], obs["correlate"]["b"]
    return obs["correlate_on"], obs["correlate_on"]


def _out(trigger: dict, a: dict, fields: dict, time: str, id_: str, raw_ref: str) -> dict:
    return {"source": trigger["source"], "account": a.get("account"), "type": trigger["event"]["type"],
            "id": id_, "time": time, "fields": fields, "raw_ref": raw_ref}


def evaluate_combination(trigger: dict, events: list[dict], now: str) -> list[dict]:
    obs = trigger["observe"]
    mode = obs["mode"]
    if mode not in ("a_and_b", "a_and_not_b"):
        raise ValueError(f"unknown combination mode {mode!r}")
    window = parse_duration(obs["within"])
    a_key, b_key = _keys(obs)
    as_, bs = _side(events, obs["a"]), _side(events, obs["b"])
    fired = []
    for a in as_:
        corr, a_t = a["fields"].get(a_key), _t(a["time"])
        partners = []
        if corr is not None:
            for b in bs:
                b_t = _t(b["time"])
                if b["fields"].get(b_key) != corr:
                    continue
                if mode == "a_and_not_b" or obs.get("order", "any") == "a_first":
                    ok = a_t <= b_t <= a_t + window
                else:
                    ok = abs(b_t - a_t) <= window
                if ok:
                    partners.append(b)
        fields = {"correlation": corr, "a_id": a["id"], "a_time": a["time"]}
        fields.update({a_key: corr} if mode == "a_and_not_b" else {})
        fields.update({f"a_{k}": v for k, v in a["fields"].items()})
        if mode == "a_and_b":
            if not partners:
                continue
            b = partners[0]
            fields.update({"b_id": b["id"], "b_time": b["time"]})
            fields.update({f"b_{k}": v for k, v in b["fields"].items()})
            fired.append(_out(trigger, a, fields, max(a["time"], b["time"], key=_t),
                              f"combo:{trigger['id']}:{a['id']}:{b['id']}", a["id"]))
        else:
            if _t(now) < a_t + window or partners:
                continue
            fired.append(_out(trigger, a, fields, now, f"combo:{trigger['id']}:{a['id']}", a["id"]))
    return fired
