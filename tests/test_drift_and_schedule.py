"""Seam 3: drift detection over run stats, the drift_check tool, and adaptive polling."""
import random
from triggerkit.health import detect_drift
from triggerkit.schedule import next_delay
from tools.drift_check import check, propose_repair
from triggerkit.items import Item
from tests.helpers import BASE

CFG = {"baseline_match_rate": 0.5, "min_window_items": 10, "drift_ratio": 0.5, "expected_silence": "P7D"}


def stats(*pairs, start="2026-12-01T00:00:00Z"):
    return [{"at": start, "prefilter_passed": p, "matched": m} for p, m in pairs]


def test_match_rate_near_baseline_is_ok():
    assert detect_drift(CFG, stats((10, 5), (10, 6)), now="2026-12-02T00:00:00Z").verdict == "ok"


def test_match_rate_far_below_baseline_is_drift_and_reports_the_rate():
    r = detect_drift(CFG, stats((10, 0), (10, 1)), now="2026-12-02T00:00:00Z")
    assert r.verdict == "drift"
    assert r.rate == 0.05


def test_too_few_prefilter_items_is_insufficient_data_not_drift():
    assert detect_drift(CFG, stats((3, 0)), now="2026-12-02T00:00:00Z").verdict == "insufficient_data"


def test_no_candidate_mail_for_longer_than_expected_silence_is_silent_not_drift():
    r = detect_drift(CFG, stats((0, 0), start="2026-11-20T00:00:00Z"), now="2026-12-02T00:00:00Z")
    assert r.verdict == "silent"


def test_no_candidate_mail_within_expected_silence_is_insufficient_data():
    r = detect_drift(CFG, stats((0, 0), start="2026-11-30T00:00:00Z"), now="2026-12-02T00:00:00Z")
    assert r.verdict == "insufficient_data"


def test_drift_check_reports_unmatched_subjects_that_passed_the_prefilter():
    trig = dict(BASE, health=CFG)
    recent = [Item(f"m{i}", "2026-12-01T00:00:00Z", {"from_domain": "mail.example.com", "subject": "Meeting invitation: round %d" % i}) for i in range(12)]
    recent.append(Item("z", "2026-12-01T00:00:00Z", {"from_domain": "other.example.org", "subject": "Interview unrelated"}))

    report = check(trig, recent, now="2026-12-02T00:00:00Z")

    assert report.verdict == "drift"
    assert report.prefilter_passed == 12 and report.matched == 0
    assert "Meeting invitation: round 0" in report.unmatched_examples


def test_repair_proposal_is_a_stub_with_a_clear_contract():
    import pytest
    with pytest.raises(NotImplementedError, match="T-12"):
        propose_repair(BASE, [], [])


SCHED = {"interval": "PT5M", "jitter": 0.2, "backoff_factor": 2, "max_interval": "PT1H"}


class Fixed:
    def __init__(self, v): self.v = v
    def random(self): return self.v


def test_delay_is_the_base_interval_after_activity():
    assert next_delay(SCHED, 0, Fixed(0.5)) == 300


def test_empty_runs_back_off_geometrically_up_to_the_cap():
    assert [next_delay(SCHED, n, Fixed(0.5)) for n in (1, 2, 3, 4, 5, 9)] == [600, 1200, 2400, 3600, 3600, 3600]


def test_jitter_stays_within_the_declared_fraction():
    lows = next_delay(SCHED, 0, Fixed(0.0)); highs = next_delay(SCHED, 0, Fixed(1.0))
    assert (lows, highs) == (240, 360)


def test_delay_never_goes_below_the_polite_minimum():
    sched = dict(SCHED, interval="PT10S")
    assert next_delay(sched, 0, Fixed(0.0), polite_min="PT1M") == 60
