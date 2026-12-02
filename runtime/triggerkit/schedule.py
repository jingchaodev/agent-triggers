"""Adaptive polling: backoff on empty runs, jitter, polite floor. Pure; rng is injected."""
from __future__ import annotations
from .durations import parse_duration


def next_delay(schedule: dict, empty_streak: int, rng, polite_min: str | None = None) -> float:
    base = parse_duration(schedule["interval"]).total_seconds()
    cap = parse_duration(schedule["max_interval"]).total_seconds() if "max_interval" in schedule else base
    delay = min(base * schedule.get("backoff_factor", 1) ** empty_streak, max(cap, base))
    jitter = schedule.get("jitter", 0)
    delay *= 1 + jitter * (2 * rng.random() - 1)
    if polite_min:
        delay = max(delay, parse_duration(polite_min).total_seconds())
    return round(delay, 3)
