"""Seam 1: the sample tester. Behaviour is observed only through check_path()."""
from tools.sample_tester import check_path
from tests.helpers import make_trigger, variant


def test_trigger_missing_id_is_reported_by_field_name(tmp_path):
    spec = variant()
    del spec["id"]
    ypath = make_trigger(tmp_path, spec)

    reports = check_path(ypath)

    assert len(reports) == 1
    assert not reports[0].ok
    assert any("'name' is a required property" in p for p in reports[0].problems)


def test_trigger_whose_samples_behave_as_declared_is_ok(tmp_path):
    ypath = make_trigger(tmp_path)

    (report,) = check_path(ypath)

    assert report.problems == []
    assert report.ok


def test_positive_sample_that_is_missed_is_reported_by_file(tmp_path):
    spec = variant(**{"match.rules": {"field": "subject", "op": "regex", "value": "(?i)zebra"}})
    ypath = make_trigger(tmp_path, spec)

    (report,) = check_path(ypath)

    assert not report.ok
    assert any("positive/p1.eml" in p and "missed" in p for p in report.problems)


def test_negative_sample_that_matches_is_a_false_alarm_reported_by_file(tmp_path):
    spec = variant(**{"match.rules": {"field": "subject", "op": "icontains", "value": "jobs"}})
    ypath = make_trigger(tmp_path, spec)

    (report,) = check_path(ypath)

    assert any("negative/n1.eml" in p and "false alarm" in p for p in report.problems)


def test_extracted_field_that_differs_from_expectation_is_reported(tmp_path):
    spec = variant()
    spec["samples"]["items"][0]["fields"] = {"role": "Janitor"}
    ypath = make_trigger(tmp_path, spec)

    (report,) = check_path(ypath)

    assert any("positive/p1.eml" in p and "role" in p and "Staff Engineer" in p for p in report.problems)


def test_sample_with_real_looking_address_fails_and_names_file_and_address(tmp_path):
    files = dict(__import__("tests.helpers", fromlist=["BASE_FILES"]).BASE_FILES)
    files["negative/n1.eml"] = files["negative/n1.eml"].replace("Hello", "write to alice.smith@gmail.com")
    ypath = make_trigger(tmp_path, variant(), files)

    (report,) = check_path(ypath)

    assert any("negative/n1.eml" in p and "alice.smith@gmail.com" in p and "privacy" in p for p in report.problems)


def test_public_sender_domain_is_allowed_only_when_the_trigger_lists_it(tmp_path):
    from tests.helpers import BASE_FILES, eml
    files = dict(BASE_FILES)
    files["positive/p1.eml"] = eml("Interview for Staff Engineer", frm="Jobs <no-reply@greenhouse.io>",
                                   mid="p1@mail.example.com")
    spec = variant(**{"match.prefilter": {"field": "from_domain", "op": "equals", "value": "greenhouse.io"}})

    (unlisted,) = check_path(make_trigger(tmp_path / "a", spec, files))
    spec["samples"]["public_sender_domains"] = ["greenhouse.io"]
    (listed,) = check_path(make_trigger(tmp_path / "b", spec, files))

    assert any("no-reply@greenhouse.io" in p for p in unlisted.problems)
    assert listed.problems == []


def test_sample_file_on_disk_but_not_listed_is_reported_as_orphan(tmp_path):
    from tests.helpers import BASE_FILES
    files = dict(BASE_FILES, **{"negative/n2.eml": BASE_FILES["negative/n1.eml"]})
    (report,) = check_path(make_trigger(tmp_path, variant(), files))
    assert any("negative/n2.eml" in p and "not listed" in p for p in report.problems)


def test_listed_sample_that_is_missing_on_disk_is_reported(tmp_path):
    from tests.helpers import BASE_FILES
    files = {k: v for k, v in BASE_FILES.items() if k != "negative/n1.eml"}
    (report,) = check_path(make_trigger(tmp_path, variant(), files))
    assert any("negative/n1.eml" in p and "missing" in p for p in report.problems)


def test_trigger_name_must_equal_folder_name(tmp_path):
    folder = make_trigger(tmp_path, variant())
    renamed = folder.with_name("other-name")
    folder.rename(renamed)
    (report,) = check_path(renamed)
    assert any("name" in p and "folder name" in p for p in report.problems)


def test_trigger_in_wrong_source_directory_is_reported_by_the_collection_check(tmp_path):
    from triggerkit.spec import collection_problems
    make_trigger(tmp_path, variant(), source_dir="github")
    (probs,) = collection_problems(tmp_path / "triggers").values()
    assert any("github" in p and "email" in p for p in probs)


def test_trigger_without_a_negative_sample_is_rejected(tmp_path):
    spec = variant()
    spec["samples"]["items"][1] = dict(spec["samples"]["items"][0], file="positive/p2.eml")
    from tests.helpers import BASE_FILES
    files = {"positive/p1.eml": BASE_FILES["positive/p1.eml"], "positive/p2.eml": BASE_FILES["positive/p1.eml"]}
    (report,) = check_path(make_trigger(tmp_path, spec, files))
    assert any("negative" in p and "at least one" in p for p in report.problems)


def test_verified_status_cannot_rest_on_synthetic_evidence_alone(tmp_path):
    spec = variant(**{"verification.status": "verified"})
    (report,) = check_path(make_trigger(tmp_path, spec))
    assert any("verified" in p and "live_observed" in p for p in report.problems)


def test_verified_status_needs_a_date_and_a_verifier(tmp_path):
    spec = variant(**{"verification.status": "verified", "verification.evidence": ["live_observed"]})
    (report,) = check_path(make_trigger(tmp_path, spec))
    assert any("last_verified" in p for p in report.problems) and any("verifier" in p for p in report.problems)


def test_invalid_regex_is_reported_with_its_location(tmp_path):
    spec = variant(**{"match.rules": {"field": "subject", "op": "regex", "value": "(unclosed"}})
    (report,) = check_path(make_trigger(tmp_path, spec))
    assert any("match.rules" in p and "regex" in p for p in report.problems)


def _v2_spec():
    """Current rules v2 match a renamed subject; retired v1 only knew the old subject."""
    spec = variant()
    spec["match"] = {
        "version": 2,
        "prefilter": {"field": "from_domain", "op": "equals", "value": "mail.example.com"},
        "rules": {"field": "subject", "op": "regex", "value": "(?i)(interview|meeting invitation)"},
    }
    spec["match_history"] = [{
        "version": 1, "retired_on": "2026-11-20", "reason": "sender renamed subject",
        "prefilter": {"field": "from_domain", "op": "equals", "value": "mail.example.com"},
        "rules": {"field": "subject", "op": "regex", "value": "(?i)interview"},
    }]
    spec["samples"]["items"][0].pop("fields")
    spec["samples"]["items"].append({
        "file": "positive/p2.eml", "expect": "match", "provenance": "synthetic",
        "why": "post-change subject format", "expect_by_version": {"1": "no_match", "2": "match"}})
    return spec


def test_sample_documents_drift_by_stating_what_the_old_version_did(tmp_path):
    from tests.helpers import BASE_FILES, eml
    files = dict(BASE_FILES, **{"positive/p2.eml": eml("Meeting invitation: Platform team", mid="p2@mail.example.com")})
    (report,) = check_path(make_trigger(tmp_path, _v2_spec(), files))
    assert report.problems == []


def test_wrong_statement_about_the_old_version_is_reported(tmp_path):
    from tests.helpers import BASE_FILES, eml
    spec = _v2_spec()
    spec["samples"]["items"][-1]["expect_by_version"]["1"] = "match"  # untrue
    files = dict(BASE_FILES, **{"positive/p2.eml": eml("Meeting invitation: Platform team", mid="p2@mail.example.com")})
    (report,) = check_path(make_trigger(tmp_path, spec, files))
    assert any("positive/p2.eml" in p and "version 1" in p for p in report.problems)


def test_command_line_exits_non_zero_when_any_trigger_fails_and_names_it(tmp_path, capsys):
    from tools.sample_tester import main
    good = variant()
    bad = variant(**{"id": "demo-bad"})
    bad["match"]["rules"] = {"field": "subject", "op": "regex", "value": "(?i)zebra"}
    make_trigger(tmp_path, good)
    make_trigger(tmp_path, bad)

    code = main([str(tmp_path / "triggers")])

    out = capsys.readouterr().out
    assert code == 1
    assert "PASS demo-interview-invite" in out and "FAIL demo-bad" in out


def test_command_line_exits_zero_when_all_pass(tmp_path, capsys):
    from tools.sample_tester import main
    make_trigger(tmp_path, variant())
    assert main([str(tmp_path / "triggers")]) == 0
