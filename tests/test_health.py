"""Seam 3: pure lifecycle, drift and polling functions. Scenarios mirror the validated prototype."""
from triggerkit.health import initial, reduce


def run(*signals, max_attempts=3):
    s = initial()
    for sig in signals:
        s = reduce(s, sig, max_attempts=max_attempts)
    return s


def test_a_dropped_match_rate_makes_a_healthy_trigger_suspect():
    assert run("match_rate_dropped").health == "suspect"


def test_too_little_mail_never_changes_health():
    s = run("too_little_mail", "too_little_mail")
    assert s.health == "healthy" and s.error is None


def test_false_alarm_returns_suspect_to_healthy():
    assert run("match_rate_dropped", "match_rate_normal").health == "healthy"


def test_happy_repair_path_swaps_version_and_releases_the_old_one_after_probation():
    s = run("match_rate_dropped", "repair_started", "proposal_ready", "backtest_passed")
    assert (s.health, s.version, s.previous_version) == ("probation", 2, 1)
    s = reduce(s, "probation_complete")
    assert (s.health, s.version, s.previous_version, s.attempts) == ("healthy", 2, None, 0)


def test_a_candidate_cannot_go_live_without_a_passing_backtest():
    s = run("match_rate_dropped", "repair_started", "proposal_ready")
    assert s.health == "candidate" and s.version == 1


def test_swapping_from_suspect_is_refused():
    s = run("match_rate_dropped", "backtest_passed")
    assert s.health == "suspect" and s.version == 1 and "Not allowed" in s.error


def test_regression_during_probation_rolls_back_to_the_previous_version():
    s = run("match_rate_dropped", "repair_started", "proposal_ready", "backtest_passed", "match_rate_dropped")
    assert (s.health, s.version, s.previous_version) == ("suspect", 1, None)
    assert s.attempts == 1  # the failed repair still counts


def test_drop_signals_during_repair_are_ignored_not_rejected():
    s = run("match_rate_dropped", "repair_started", "match_rate_dropped")
    assert s.health == "repairing" and s.error is None


def test_three_failed_repairs_end_in_broken_and_only_a_user_reset_leaves_it():
    s = run("match_rate_dropped", "repair_started", "proposal_failed", "repair_started", "proposal_failed",
            "repair_started", "proposal_failed")
    assert s.health == "broken"
    assert reduce(s, "repair_started").error is not None
    assert reduce(s, "user_reset").health == "suspect"


def test_a_failed_backtest_returns_to_suspect_with_the_old_rule_still_current():
    s = run("match_rate_dropped", "repair_started", "proposal_ready", "backtest_failed")
    assert (s.health, s.version) == ("suspect", 1)
