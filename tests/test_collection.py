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
    assert len(reports) == 8


def test_shipped_triggers_cover_the_planned_sources():
    ids = {r.trigger_id for r in check_path(TRIGGERS)}
    assert ids == {
        "cloud-status-incident-opened", "github-release-published", "recruiter-interview-invite",
        "billing-payment-failed", "parcel-delivery-exception", "flight-schedule-change",
        "trusted-traveler-status-update", "order-not-shipped"}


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
