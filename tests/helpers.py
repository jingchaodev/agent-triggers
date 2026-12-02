"""Builders for trigger directories used by tests. Test data is hand-written literals."""
from __future__ import annotations
import copy
from pathlib import Path
import yaml

EML_TEMPLATE = (
    "From: {frm}\r\nTo: you@example.com\r\nSubject: {subject}\r\n"
    "Date: {date}\r\nMessage-ID: <{mid}>\r\nMIME-Version: 1.0\r\n"
    "Content-Type: text/plain; charset=utf-8\r\n\r\n{body}\r\n"
)


def eml(subject, frm="Jobs <no-reply@mail.example.com>", mid="m1@mail.example.com",
        date="Tue, 01 Dec 2026 09:00:00 -0800", body="Hello"):
    return EML_TEMPLATE.format(frm=frm, subject=subject, mid=mid, date=date, body=body)


BASE = {
    "spec_version": 1,
    "id": "demo-interview-invite",
    "title": "Demo interview invite",
    "description": "Fires on interview scheduling mail in the demo.",
    "source": "email",
    "observe": {"method": "email_message"},
    "match": {
        "version": 1,
        "prefilter": {"field": "from_domain", "op": "equals", "value": "mail.example.com"},
        "rules": {"field": "subject", "op": "regex", "value": "(?i)interview"},
        "extract": {"role": {"from": "subject", "regex": "(?i)interview for (?P<role>[A-Za-z ]+)", "group": 1}},
    },
    "event": {"type": "recruiting.interview_invite", "summary": "Interview: {subject}"},
    "action": {"kind": "notify", "read_only": True},
    "samples": {
        "items": [
            {"file": "positive/p1.eml", "expect": "match", "provenance": "synthetic",
             "why": "plain invite", "fields": {"role": "Staff Engineer"}},
            {"file": "negative/n1.eml", "expect": "no_match", "provenance": "synthetic",
             "why": "newsletter from same sender"},
        ]
    },
    "verification": {"status": "draft", "last_verified": None, "verifier": None,
                     "evidence": ["synthetic_samples"], "known_failures": []},
}

BASE_FILES = {
    "positive/p1.eml": eml("Interview for Staff Engineer: pick a time", mid="p1@mail.example.com"),
    "negative/n1.eml": eml("Ten jobs you may like this week", mid="n1@mail.example.com"),
}


def make_trigger(root: Path, spec: dict | None = None, files: dict | None = None,
                 source_dir: str = "email") -> Path:
    """Write triggers/<source_dir>/<id>.yaml plus its samples dir; return the trigger yaml path."""
    spec = copy.deepcopy(BASE if spec is None else spec)
    files = BASE_FILES if files is None else files
    tdir = root / "triggers" / source_dir
    tdir.mkdir(parents=True, exist_ok=True)
    ypath = tdir / f"{spec.get('id', 'unnamed')}.yaml"
    ypath.write_text(yaml.safe_dump(spec, sort_keys=False))
    sdir = tdir / f"{spec.get('id', 'unnamed')}.samples"
    for rel, text in files.items():
        p = sdir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    return ypath


def variant(**overrides) -> dict:
    """Deep-copy BASE and apply dotted-path overrides, e.g. variant(**{'match.version': 2})."""
    spec = copy.deepcopy(BASE)
    for dotted, value in overrides.items():
        node = spec
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node[part]
        if value is DELETE:
            node.pop(parts[-1], None)
        else:
            node[parts[-1]] = value
    return spec


DELETE = object()
