"""Sample tester: validates Triggers and runs their Samples. Interface: check_path(path)."""
from __future__ import annotations
from dataclasses import dataclass, field
import re
from pathlib import Path
from triggerkit import spec as specmod
from triggerkit.match import evaluate
from triggerkit.sources import parse_sample
from triggerkit.absence import evaluate_absence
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


def _structure_problems(spec: dict, ypath: Path) -> list[str]:
    out = []
    if spec["id"] != ypath.stem:
        out.append(f"id {spec['id']!r} must equal the file name {ypath.stem!r}")
    if ypath.parent.name != spec["source"]:
        out.append(f"directory {ypath.parent.name!r} must equal source {spec['source']!r}")
    sdir = ypath.with_name(ypath.stem + ".samples")
    listed = {s["file"] for s in spec["samples"]["items"]}
    for rel in sorted(listed):
        if not (sdir / rel).is_file():
            out.append(f"sample {rel}: missing on disk")
    if sdir.is_dir():
        for f in sorted(p for p in sdir.rglob("*") if p.is_file()):
            rel = f.relative_to(sdir).as_posix()
            if rel not in listed:
                out.append(f"sample {rel}: on disk but not listed in samples.items")
    out.extend(_verification_problems(spec["verification"]))
    out.extend(_regex_problems(spec))
    expects = {s["expect"] for s in spec["samples"]["items"]}
    if "match" not in expects:
        out.append("samples: need at least one positive (expect: match) sample")
    if "no_match" not in expects:
        out.append("samples: need at least one negative (expect: no_match) sample")
    return out


def _verification_problems(v: dict) -> list[str]:
    out = []
    if v["status"] == "verified":
        if "live_observed" not in v["evidence"]:
            out.append("verification: status 'verified' requires 'live_observed' in evidence (synthetic or public samples alone only support 'draft')")
        if not v.get("last_verified") or not v.get("verifier"):
            out.append("verification: status 'verified' requires last_verified and verifier")
    return out


def _walk_rule(rule, where):
    if rule is None:
        return
    if "all" in rule or "any" in rule:
        for i, r in enumerate(rule.get("all") or rule.get("any")):
            yield from _walk_rule(r, f"{where}[{i}]")
    elif "not" in rule:
        yield from _walk_rule(rule["not"], where)
    else:
        yield where, rule


def _regex_problems(spec: dict) -> list[str]:
    out = []
    blocks = [("match", spec.get("match"))] + [(f"match_history[v{h['version']}]", h) for h in spec.get("match_history", [])]
    for label, block in blocks:
        if not block:
            continue
        for key in ("prefilter", "rules"):
            for where, leaf in _walk_rule(block.get(key), f"{label}.{key}"):
                if leaf["op"] == "regex":
                    try:
                        re.compile(leaf["value"])
                    except re.error as e:
                        out.append(f"{where}: invalid regex {leaf['value']!r}: {e}")
        for name, ex in (block.get("extract") or {}).items():
            try:
                re.compile(ex["regex"])
            except re.error as e:
                out.append(f"{label}.extract.{name}: invalid regex {ex['regex']!r}: {e}")
    return out


def _check_absence_sample(spec, s, path, report):
    timeline = json.loads(path.read_text())
    fired = evaluate_absence(spec, timeline["events"], timeline["now"])
    if s["expect"] == "match" and not fired:
        report.problems.append(f"sample {s['file']}: missed (expected the absence to fire, it did not)")
    if s["expect"] == "no_match" and fired:
        report.problems.append(f"sample {s['file']}: false alarm (absence fired but should not have)")
    if s["expect"] == "match" and fired:
        for name, want in (s.get("fields") or {}).items():
            got = fired[0]["fields"].get(name)
            if got != want:
                report.problems.append(f"sample {s['file']}: field {name!r} expected {want!r}, got {got!r}")


def check_path(path) -> list[TriggerReport]:
    path = Path(path)
    files = [path] if path.is_file() else sorted(path.rglob("*.yaml"))
    return [_check_one(f) for f in files]


def _check_one(ypath: Path) -> TriggerReport:
    spec = specmod.load_yaml(ypath)
    report = TriggerReport(trigger_id=str(spec.get("id", ypath.stem)), path=ypath)
    report.problems.extend(specmod.schema_problems(spec))
    if report.problems:
        return report
    problems = _structure_problems(spec, ypath)
    report.problems.extend(problems)
    if problems:
        return report
    sdir = ypath.with_name(ypath.stem + ".samples")
    public = spec["samples"].get("public_sender_domains", [])
    for s in spec["samples"]["items"]:
        report.problems.extend(_privacy_problems(s["file"], (sdir / s["file"]).read_text(errors="replace"), public))
        if spec["observe"]["method"] == "absence":
            _check_absence_sample(spec, s, sdir / s["file"], report)
            continue
        item = parse_sample(spec, sdir / s["file"])
        out = evaluate(spec, item)
        if s["expect"] == "match" and not out.matched:
            report.problems.append(f"sample {s['file']}: missed (expected match, got no match)")
        if s["expect"] == "no_match" and out.matched:
            report.problems.append(f"sample {s['file']}: false alarm (expected no match, but it matched)")
        for ver, want in sorted((s.get("expect_by_version") or {}).items()):
            got = evaluate(spec, item, version=int(ver)).matched
            if got != (want == "match"):
                report.problems.append(f"sample {s['file']}: under rule version {ver} expected {want}, but it {'matched' if got else 'did not match'}")
        if s["expect"] == "match" and out.matched:
            for name, want in (s.get("fields") or {}).items():
                got = out.extracted.get(name)
                if got != want:
                    report.problems.append(f"sample {s['file']}: field {name!r} expected {want!r}, got {got!r}")
    return report


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Validate Triggers and run their Samples")
    ap.add_argument("path", nargs="?", default="triggers", help="a trigger .yaml or a directory (default: triggers)")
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
