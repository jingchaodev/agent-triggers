"""Health: lifecycle reducer (lifted from the validated prototype) and drift detection from Match Rate.

Pure functions only. Health is runtime state per Trigger Instance; it never lives in the Trigger file.
"""
from __future__ import annotations
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from .durations import parse_duration


@dataclass(frozen=True)
class HealthState:
    health: str = "healthy"  # healthy | suspect | repairing | candidate | probation | broken
    version: int = 1
    previous_version: int | None = None
    attempts: int = 0
    error: str | None = None
    info: str | None = None


def initial() -> HealthState:
    return HealthState()


def reduce(s: HealthState, signal: str, max_attempts: int = 3) -> HealthState:
    def to(**kw):
        return replace(s, error=None, info=kw.pop("info", None), **kw)

    def illegal(why=""):
        return replace(s, error=f"Not allowed: {signal!r} while {s.health}. {why}".strip(), info=None)

    exhausted = s.attempts >= max_attempts
    h = s.health
    if signal == "too_little_mail":
        return to(info="Too little mail to judge; quiet is not breakage.")
    if signal == "match_rate_dropped":
        if h == "healthy":
            return to(health="suspect", info="Match rate fell below baseline.")
        if h == "probation":
            return to(health="suspect", version=s.previous_version, previous_version=None,
                      info=f"Regression during probation: rolled back to version {s.previous_version}.")
        return to(info=f"Already {h}; drop signal ignored.")
    if signal == "match_rate_normal":
        if h == "suspect":
            return to(health="healthy", attempts=0, info="False alarm.")
        if h == "broken":
            return illegal()
        return to(info="Nothing to do.")
    if signal == "repair_started":
        if h != "suspect":
            return illegal("Repair only starts from suspect.")
        if exhausted:
            return to(health="broken", info="Retry budget used up.")
        return to(health="repairing", attempts=s.attempts + 1)
    if signal == "proposal_ready":
        return to(health="candidate", info="Candidate ready; not live until it passes backtest.") if h == "repairing" else illegal()
    if signal in ("proposal_failed", "backtest_failed"):
        need = "repairing" if signal == "proposal_failed" else "candidate"
        if h != need:
            return illegal()
        return to(health="broken", info="Out of attempts; old rule stays.") if exhausted else to(health="suspect", info="Candidate rejected; old rule still current.")
    if signal == "backtest_passed":
        if h != "candidate":
            return illegal("Only a candidate can be swapped in.")
        return to(health="probation", previous_version=s.version, version=s.version + 1)
    if signal == "probation_complete":
        return to(health="healthy", previous_version=None, attempts=0) if h == "probation" else illegal()
    if signal == "user_reset":
        return to(health="suspect", attempts=0) if h == "broken" else illegal()
    return illegal("Unknown signal.")


@dataclass(frozen=True)
class DriftReport:
    verdict: str  # ok | drift | insufficient_data | silent
    rate: float | None
    prefilter_passed: int
    matched: int


def _t(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def detect_drift(cfg: dict, stats: list[dict], now: str) -> DriftReport:
    """Judge Match Rate = matched / prefilter_passed over `stats` against cfg['baseline_match_rate'].

    Never judges on fewer than cfg['min_window_items'] Items. Zero candidate mail for longer than
    cfg['expected_silence'] is 'silent', a different thing from drift (ADR 0006).
    """
    passed = sum(x["prefilter_passed"] for x in stats)
    matched = sum(x["matched"] for x in stats)
    if passed == 0:
        silence = cfg.get("expected_silence")
        if silence and stats and _t(now) - _t(min(x["at"] for x in stats)) >= parse_duration(silence):
            return DriftReport("silent", None, 0, 0)
        return DriftReport("insufficient_data", None, 0, 0)
    if passed < cfg.get("min_window_items", 10):
        return DriftReport("insufficient_data", matched / passed, passed, matched)
    rate = matched / passed
    floor = cfg["baseline_match_rate"] * cfg.get("drift_ratio", 0.5)
    return DriftReport("drift" if rate < floor else "ok", rate, passed, matched)
