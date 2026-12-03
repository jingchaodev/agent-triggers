"""The folder format (SPEC.md): TRIGGER.md + rules.yaml + samples/ + VERIFICATION.md, its loader and its validator."""
import copy
import yaml
from tests.helpers import BASE, BASE_FILES, make_trigger, variant
from triggerkit import spec as specmod
from tools.validate import main as validate_main


def _fm(folder):
    return specmod.split_frontmatter((folder / "TRIGGER.md").read_text())


def test_round_trip_write_then_load_gives_the_same_compiled_trigger(tmp_path):
    folder = make_trigger(tmp_path)
    loaded = specmod.load_trigger(folder)
    want = copy.deepcopy(BASE)
    assert loaded == want


def test_load_accepts_the_folder_or_its_TRIGGER_md(tmp_path):
    folder = make_trigger(tmp_path)
    assert specmod.load_trigger(folder / "TRIGGER.md") == specmod.load_trigger(folder)


def test_written_folder_has_the_layout_and_only_the_three_required_frontmatter_fields(tmp_path):
    folder = make_trigger(tmp_path)
    assert folder.name == BASE["id"] and folder.parent.name == "email"
    assert sorted(p.name for p in folder.iterdir()) == ["TRIGGER.md", "rules.yaml", "samples"]
    assert (folder / "samples/positive/p1.eml").is_file() and (folder / "samples/negative/n1.eml").is_file()
    fm, body = _fm(folder)
    assert set(fm) == {"name", "description", "source"}
    for heading in specmod.REQUIRED_SECTIONS:
        assert f"## {heading}" in body
    rules = yaml.safe_load((folder / "rules.yaml").read_text())
    assert "name" not in rules and "verification" not in rules and "skill" not in rules.get("action", {})


def test_skill_action_lives_in_frontmatter_and_round_trips(tmp_path):
    spec = variant(**{"action": {"kind": "skill", "skill": "recruiter-triage", "prompt": "Summarise.", "read_only": True}})
    folder = make_trigger(tmp_path, spec)
    fm, _ = _fm(folder)
    assert fm["action"] == {"skill": "recruiter-triage"}
    assert specmod.load_trigger(folder)["action"] == spec["action"]


def test_verified_trigger_writes_status_and_a_verification_record(tmp_path):
    spec = variant(**{"verification": {"status": "verified", "last_verified": "2026-12-02", "verifier": "someone",
                                       "evidence": ["synthetic_samples", "live_observed"], "known_failures": ["misses X"]}})
    folder = make_trigger(tmp_path, spec)
    fm, _ = _fm(folder)
    assert fm["status"] == "verified"
    vfm, _ = specmod.split_frontmatter((folder / "VERIFICATION.md").read_text())
    assert vfm == {"last_verified": "2026-12-02", "verifier": "someone", "evidence": ["synthetic_samples", "live_observed"]}
    assert specmod.load_trigger(folder)["verification"] == spec["verification"]
    assert specmod.folder_problems(folder) == []


def test_valid_folder_has_no_problems(tmp_path):
    assert specmod.folder_problems(make_trigger(tmp_path)) == []


def _problems_after(tmp_path, mutate):
    folder = make_trigger(tmp_path)
    mutate(folder)
    return specmod.folder_problems(folder)


def _edit_fm(folder, fn):
    fm, body = _fm(folder)
    fn(fm)
    (folder / "TRIGGER.md").write_text(specmod.join_frontmatter(fm, body))


def _edit_rules(folder, fn):
    rules = yaml.safe_load((folder / "rules.yaml").read_text())
    fn(rules)
    (folder / "rules.yaml").write_text(yaml.safe_dump(rules, sort_keys=False))


def test_missing_TRIGGER_md_is_reported(tmp_path):
    assert any("TRIGGER.md" in p for p in _problems_after(tmp_path, lambda f: (f / "TRIGGER.md").unlink()))


def test_TRIGGER_md_without_frontmatter_is_reported(tmp_path):
    assert any("frontmatter" in p for p in _problems_after(tmp_path, lambda f: (f / "TRIGGER.md").write_text("# no frontmatter\n")))


def test_each_required_frontmatter_field_is_required(tmp_path):
    for key in ("name", "description", "source"):
        probs = _problems_after(tmp_path / key, lambda f: _edit_fm(f, lambda fm: fm.pop(key)))
        assert any(key in p for p in probs), key


def test_name_must_equal_folder_name_and_be_kebab_case(tmp_path):
    assert any("folder" in p for p in _problems_after(tmp_path / "a", lambda f: _edit_fm(f, lambda fm: fm.update(name="other-name"))))
    assert _problems_after(tmp_path / "b", lambda f: _edit_fm(f, lambda fm: fm.update(name="Bad_Name")))


def test_unknown_frontmatter_key_is_reported_but_metadata_is_allowed(tmp_path):
    assert _problems_after(tmp_path / "a", lambda f: _edit_fm(f, lambda fm: fm.update(colour="blue")))
    assert _problems_after(tmp_path / "b", lambda f: _edit_fm(f, lambda fm: fm.update(metadata={"owner": "x"}))) == []


def test_body_needs_the_four_natural_language_sections(tmp_path):
    def drop(f):
        fm, body = _fm(f)
        (f / "TRIGGER.md").write_text(specmod.join_frontmatter(fm, body.replace("## False positives", "## Other")))
    assert any("False positives" in p for p in _problems_after(tmp_path, drop))


def test_rules_yaml_is_required_and_schema_checked(tmp_path):
    assert any("rules.yaml" in p for p in _problems_after(tmp_path / "a", lambda f: (f / "rules.yaml").unlink()))
    assert any("event" in p for p in _problems_after(tmp_path / "b", lambda f: _edit_rules(f, lambda r: r.pop("event"))))
    assert any("regex" in p for p in _problems_after(tmp_path / "c", lambda f: _edit_rules(f, lambda r: r["match"]["rules"].update(value="(unclosed"))))


def test_samples_must_be_listed_present_and_in_the_folder_their_expectation_names(tmp_path):
    assert any("missing" in p for p in _problems_after(tmp_path / "a", lambda f: (f / "samples/negative/n1.eml").unlink()))
    assert any("not listed" in p for p in _problems_after(tmp_path / "b", lambda f: (f / "samples/negative/extra.eml").write_text("x")))
    def flip(f):
        _edit_rules(f, lambda r: r["samples"]["items"][1].update(expect="match"))
    assert any("negative/" in p for p in _problems_after(tmp_path / "c", flip))


def test_status_other_than_draft_needs_a_verification_record_with_live_evidence(tmp_path):
    assert any("VERIFICATION.md" in p for p in _problems_after(tmp_path / "a", lambda f: _edit_fm(f, lambda fm: fm.update(status="verified"))))
    def weak(f):
        _edit_fm(f, lambda fm: fm.update(status="verified"))
        (f / "VERIFICATION.md").write_text(specmod.join_frontmatter({"last_verified": "2026-12-02", "verifier": "x", "evidence": ["synthetic_samples"]}, "Notes.\n"))
    assert any("live_observed" in p for p in _problems_after(tmp_path / "b", weak))


def test_cross_file_rules_derived_source_and_skill_prompt(tmp_path):
    def derived_method(f):
        _edit_rules(f, lambda r: (r.pop("match"), r.update(observe={"method": "absence", "mode": "heartbeat", "expect_event_type": "x.y", "every": "P1D"})))
    assert any("derived" in p for p in _problems_after(tmp_path / "a", derived_method))
    assert any("prompt" in p for p in _problems_after(tmp_path / "b", lambda f: _edit_rules(f, lambda r: r.setdefault("action", {}).update(prompt="do it"))))


def test_validate_command_passes_the_collection_and_fails_a_broken_fixture(tmp_path, capsys):
    assert validate_main(["triggers"]) == 0
    assert "18/18" in capsys.readouterr().out
    folder = make_trigger(tmp_path)
    _edit_fm(folder, lambda fm: fm.pop("description"))
    assert validate_main([str(folder)]) == 1
    out = capsys.readouterr().out
    assert "FAIL" in out and "description" in out


def test_collection_layout_parent_directory_equals_source(tmp_path, capsys):
    folder = make_trigger(tmp_path, source_dir="web")
    assert validate_main([str(tmp_path / "triggers")]) == 1
    assert "source" in capsys.readouterr().out


def test_committed_broken_fixture_is_rejected_for_each_planted_defect():
    from pathlib import Path
    probs = specmod.folder_problems(Path(__file__).parent / "fixtures" / "broken-trigger")
    for needle in ("'description' is a required property", "must equal the folder name", "'## False positives'", "needs a VERIFICATION.md"):
        assert any(needle in p for p in probs), needle
