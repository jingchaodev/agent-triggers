"""The shipped collection must stay green under the tester, and an email Trigger must run end to end on its own Samples."""
import json
from pathlib import Path
from tools.sample_tester import check_path
from triggerkit.runtime import Runtime
from triggerkit.sources import EmlFolderSource
from triggerkit import spec as specmod

REPO = Path(__file__).resolve().parents[1]
TRIGGERS = REPO / "triggers"


def test_every_shipped_trigger_passes_the_sample_tester():
    reports = check_path(TRIGGERS)
    failing = {r.trigger_id: r.problems for r in reports if not r.ok}
    assert failing == {}
    assert len(reports) == 18


def test_shipped_triggers_cover_the_planned_sources():
    ids = {r.trigger_id for r in check_path(TRIGGERS)}
    assert ids == {
        "cloud-status-incident-opened", "github-release-published", "recruiter-interview-invite",
        "billing-payment-failed", "parcel-delivery-exception", "flight-schedule-change",
        "trusted-traveler-status-update", "order-not-shipped",
        "application-no-response", "backup-success-missing", "payment-failed-not-recovered", "flight-change-calendar-conflict",
        "new-device-login", "free-trial-ending", "tax-form-1099-ready", "github-advisory-critical-published",
        "job-posting-new", "terms-of-service-changed"}


def test_runtime_turns_the_recruiter_samples_into_exactly_the_positive_events(tmp_path):
    ypath = TRIGGERS / "email" / "recruiter-interview-invite.yaml"
    trigger = specmod.load_yaml(ypath)
    folder = ypath.with_name(ypath.stem + ".samples")
    rt = Runtime(tmp_path / "s.sqlite")
    src = EmlFolderSource(folder, account="you@example.com")

    first = rt.run_once(trigger, src, now="2026-12-02T12:00:00Z")
    second = rt.run_once(trigger, src, now="2026-12-02T12:05:00Z")

    assert first.items_seen == 5 and first.emitted == 2 and first.prefilter_passed == 4
    assert second.emitted == 0
    assert sorted(e["fields"]["company"] for e in rt.events(trigger["id"])) == ["Acme Robotics", "Northwind Labs"]


def test_command_line_runs_a_trigger_over_a_folder_and_prints_events_as_json_lines(tmp_path, capsys):
    from triggerkit.cli import main
    ypath = TRIGGERS / "email" / "billing-payment-failed.yaml"
    folder = ypath.with_name(ypath.stem + ".samples")
    code = main(["run", str(ypath), str(folder), "--db", str(tmp_path / "s.sqlite"), "--now", "2026-12-02T12:00:00Z"])
    lines = [json.loads(l) for l in capsys.readouterr().out.strip().splitlines() if l.startswith("{")]
    assert code == 0
    assert sorted(l["fields"]["vendor"] for l in lines) == ["Example Cloud Billing", "Notes App"]


# ---------------------------------------------------------------- phase 2: shipped triggers working end to end
def _load(rel):
    ypath = TRIGGERS / rel
    return specmod.load_yaml(ypath), ypath.with_name(ypath.stem + ".samples")


def test_shipped_payment_chain_failed_emails_become_unrecovered_events_after_three_days(tmp_path):
    failed, folder = _load("email/billing-payment-failed.yaml")
    unrecovered, _ = _load("derived/payment-failed-not-recovered.yaml")
    rt = Runtime(tmp_path / "s.sqlite")
    rt.run_once(failed, EmlFolderSource(folder, account="you@example.com"), now="2026-12-02T12:00:00Z")

    assert rt.run_derived(unrecovered, now="2026-12-02T12:00:00Z").emitted == 0
    assert rt.run_derived(unrecovered, now="2026-12-06T12:00:00Z").emitted == 2
    assert sorted(e["fields"]["vendor"] for e in rt.events("payment-failed-not-recovered")) == ["Example Cloud Billing", "Notes App"]


def test_shipped_flight_chain_departure_date_from_mail_correlates_with_a_calendar_event(tmp_path):
    from triggerkit.items import Item
    flight, folder = _load("email/flight-schedule-change.yaml")
    conflict, _ = _load("derived/flight-change-calendar-conflict.yaml")
    rt = Runtime(tmp_path / "s.sqlite")
    rt.run_once(flight, EmlFolderSource(folder, account="you@example.com"), now="2026-12-02T12:00:00Z")

    class Calendar:
        account = "calendar"
        def fetch(self, cursor):
            return iter([Item(id="c1", time="2026-12-01T20:00:00Z", fields={"date": "2026-12-10", "title": "Team offsite"})]), "x"
    cal = {"id": "calendar-demo", "source": "email", "observe": {"method": "email_message"},
           "match": {"version": 1, "rules": {"field": "date", "op": "exists"}},
           "event": {"type": "calendar.event_scheduled", "summary": "s", "fields": ["date", "title"]}}
    rt.run_once(cal, Calendar(), now="2026-12-02T12:00:00Z")

    assert rt.run_derived(conflict, now="2026-12-02T12:00:00Z").emitted == 1
    assert rt.events("flight-change-calendar-conflict")[0]["fields"]["summary"] == 'Flight UA 1234 changed; calendar has "Team offsite" on 2026-12-10'


def test_shipped_job_posting_trigger_baselines_then_emits_only_the_new_matching_role(tmp_path):
    from triggerkit.samples import read_snapshots
    from triggerkit.snapshot_sources import ListDiffSource
    trigger, folder = _load("web/job-posting-new.yaml")
    prev, cur = read_snapshots(folder / "positive" / "one-new-role.snap")
    rt = Runtime(tmp_path / "s.sqlite")
    first = rt.run_once(trigger, ListDiffSource(lambda: prev, trigger["observe"], "web", "2026-12-01T00:00:00Z"), now="2026-12-01T00:00:00Z")
    second = rt.run_once(trigger, ListDiffSource(lambda: cur, trigger["observe"], "web", "2026-12-02T00:00:00Z"), now="2026-12-02T00:00:00Z")
    assert (first.items_seen, first.emitted, second.emitted) == (0, 0, 1)
    assert rt.events("job-posting-new")[0]["fields"]["summary"] == "New posting: Senior Platform Engineer (Remote)"


def test_shipped_advisory_trigger_over_a_feed_file_emits_only_the_non_malware_critical_entry(tmp_path):
    from triggerkit.sources import FeedFileSource
    trigger, folder = _load("github/github-advisory-critical-published.yaml")
    rt = Runtime(tmp_path / "s.sqlite")
    for name in ("critical-npm.xml", "malware-critical.xml", "moderate-only.xml"):
        sub = "negative" if name != "critical-npm.xml" else "positive"
        rt.run_once(trigger, FeedFileSource(folder / sub / name, "github", "2026-12-02T12:00:00Z"), now="2026-12-02T12:00:00Z")
    events = rt.events("github-advisory-critical-published")
    assert [e["id"] for e in events] == ["tag:github.com,2008:GHSA-aaaa-bbbb-cccc"]
    assert events[0]["fields"]["summary"] == "critical advisory in demo-parser (npm), fixed in 2.0.1"
