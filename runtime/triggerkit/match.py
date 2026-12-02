"""Pure evaluation of Match Rules against one Item. Interface: evaluate(trigger, item, version=None)."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from .items import Item


@dataclass
class Outcome:
    matched: bool
    prefilter_passed: bool
    extracted: dict = field(default_factory=dict)
    rule_version: int | None = None


def _get(fields: dict, dotted: str):
    node = fields
    for part in dotted.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return node


def _leaf(rule: dict, fields: dict) -> bool:
    op, want = rule["op"], rule.get("value")
    got = _get(fields, rule["field"])
    if op == "exists":
        return (got is not None) == (True if want is None else bool(want))
    if got is None:
        return False
    if op == "equals":
        return got == want
    if op == "not_equals":
        return got != want
    if op == "contains":
        return want in got
    if op == "icontains":
        return str(want).lower() in str(got).lower()
    if op == "regex":
        return re.search(want, str(got)) is not None
    if op == "in":
        return got in want
    if op == "gt":
        return float(got) > float(want)
    if op == "lt":
        return float(got) < float(want)
    raise ValueError(f"unknown operator {op!r}")


def eval_rule(rule: dict | None, fields: dict) -> bool:
    if rule is None:
        return True
    if "all" in rule:
        return all(eval_rule(r, fields) for r in rule["all"])
    if "any" in rule:
        return any(eval_rule(r, fields) for r in rule["any"])
    if "not" in rule:
        return not eval_rule(rule["not"], fields)
    return _leaf(rule, fields)


def rules_for_version(trigger: dict, version: int | None) -> dict:
    current = trigger["match"]
    if version is None or version == current["version"]:
        return current
    for old in trigger.get("match_history", []):
        if old["version"] == version:
            return old
    raise KeyError(f"no rule version {version} in {trigger['id']}")


def evaluate(trigger: dict, item: Item, version: int | None = None) -> Outcome:
    rules = rules_for_version(trigger, version)
    used_version = rules.get("version", version)
    if not eval_rule(rules.get("prefilter"), item.fields):
        return Outcome(False, False, {}, used_version)
    if not eval_rule(rules["rules"], item.fields):
        return Outcome(False, True, {}, used_version)
    extracted: dict = {}
    for name, spec in (rules.get("extract") or {}).items():
        src = _get(item.fields, spec["from"])
        m = re.search(spec["regex"], str(src)) if src is not None else None
        if m is None:
            if spec.get("required"):
                return Outcome(False, True, {}, used_version)
            continue
        extracted[name] = m.group(spec.get("group", 0))
    return Outcome(True, True, extracted, used_version)
