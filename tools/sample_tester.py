"""Sample tester: validates Trigger folders (SPEC.md) and runs their Samples. Interface: check_path(path)."""
from __future__ import annotations
from dataclasses import dataclass, field
import re
from pathlib import Path
from triggerkit import spec as specmod
from triggerkit.match import evaluate
from triggerkit.samples import sample_items
from triggerkit.absence import evaluate_absence
from triggerkit.combine import evaluate_combination
import json


@dataclass
class TriggerReport:
    trigger_id: str
    path: Path
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")
RESERVED_SUFFIXES = (".example", ".test", ".invalid", ".localhost")
RESERVED_DOMAINS = ("example.com", "example.org", "example.net")


def _domain_allowed(domain: str, public: list[str]) -> bool:
    d = domain.lower().rstrip(".")
    if d.endswith(RESERVED_SUFFIXES):
        return True
    for base in RESERVED_DOMAINS + tuple(x.lower() for x in public):
        if d == base or d.endswith("." + base):
            return True
    return False


def _privacy_problems(rel: str, text: str, public: list[str]) -> list[str]:
    out = []
    for m in EMAIL_RE.finditer(text):
        if not _domain_allowed(m.group(1), public):
            out.append(f"sample {rel}: privacy: address {m.group(0)} is not on a reserved or listed public domain")
    return out


def _check_derived_sample(spec, s, path, report):
    """Absence and combination Samples are JSON timelines: {now, since?, events:[...]}."""
    timeline = json.loads(path.read_text())
    if spec["observe"]["method"] == "combination":
        fired = evaluate_combination(spec, timeline["events"], timeline["now"])
    else:
        fired = evaluate_absence(spec, timeline["events"], timeline["now"], since=timeline.get("since"))
    if s["expect"] == "match" and not fired:
        report.problems.append(f"sample {s['file']}: missed (expected the trigger to fire, it did not)")
    if s["expect"] == "no_match" and fired:
        report.problems.append(f"sample {s['file']}: false alarm (trigger fired but should not have)")
    if s["expect"] == "match" and fired:
        for name, want in (s.get("fields") or {}).items():
            got = fired[0]["fields"].get(name)
            if got != want:
                report.problems.append(f"sample {s['file']}: field {name!r} expected {want!r}, got {got!r}")


def check_path(path) -> list[TriggerReport]:
    """Validate (SPEC.md) and run the samples of one trigger folder, or of every folder under a directory."""
    return [_check_one(f) for f in specmod.find_triggers(path)]


def _check_one(folder: Path) -> TriggerReport:
    report = TriggerReport(trigger_id=folder.name, path=folder)
    report.problems.extend(specmod.folder_problems(folder))
    if report.problems:
        return report
    spec = specmod.load_trigger(folder)
    report.trigger_id = spec["id"]
    sdir = specmod.samples_dir(folder)
    public = spec["samples"].get("public_sender_domains", [])
    for s in spec["samples"]["items"]:
        report.problems.extend(_privacy_problems(s["file"], (sdir / s["file"]).read_text(errors="replace"), public))
        if spec["observe"]["method"] in ("absence", "combination"):
            _check_derived_sample(spec, s, sdir / s["file"], report)
            continue
        try:
            items = sample_items(spec, sdir / s["file"])
        except Exception as exc:  # noqa: BLE001 - an unreadable sample is a problem to report, not a crash
            report.problems.append(f"sample {s['file']}: unreadable: {exc}")
            continue
        outs = [evaluate(spec, item) for item in items]
        hit = next((o for o in outs if o.matched), None)
        matched = hit is not None
        if s["expect"] == "match" and not matched:
            report.problems.append(f"sample {s['file']}: missed (expected match, got no match)")
        if s["expect"] == "no_match" and matched:
            report.problems.append(f"sample {s['file']}: false alarm (expected no match, but it matched)")
        for ver, want in sorted((s.get("expect_by_version") or {}).items()):
            got = any(evaluate(spec, item, version=int(ver)).matched for item in items)
            if got != (want == "match"):
                report.problems.append(f"sample {s['file']}: under rule version {ver} expected {want}, but it {'matched' if got else 'did not match'}")
        if s["expect"] == "match" and hit:
            item = items[outs.index(hit)]
            for name, want in (s.get("fields") or {}).items():
                got = hit.extracted.get(name, item.fields.get(name))
                if got != want:
                    report.problems.append(f"sample {s['file']}: field {name!r} expected {want!r}, got {got!r}")
    return report


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Validate Triggers and run their Samples")
    ap.add_argument("path", nargs="?", default="triggers", help="a trigger folder or a directory of them (default: triggers)")
    args = ap.parse_args(argv)
    reports = check_path(args.path)
    if not reports:
        print(f"no triggers found under {args.path}")
        return 1
    for r in reports:
        print(f"{'PASS' if r.ok else 'FAIL'} {r.trigger_id}")
        for p in r.problems:
            print(f"     - {p}")
    failed = sum(not r.ok for r in reports)
    print(f"{len(reports) - failed}/{len(reports)} triggers pass")
    return 1 if failed else 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
