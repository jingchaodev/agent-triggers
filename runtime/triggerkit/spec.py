"""Load, write and validate Trigger folders (SPEC.md). Reference implementation; the spec is SPEC.md.

A Trigger folder:
    <name>/TRIGGER.md        frontmatter (name, description, source; optional action.skill, status, tags, metadata) + prose
    <name>/rules.yaml        the executable part (observe, match, event, ...) and the sample index
    <name>/samples/          positive/ and negative/
    <name>/VERIFICATION.md   required when status is not draft

Consumers work with the *compiled* Trigger: one dict that merges the files (id, title, description, source, observe,
match, event, action, samples, verification, ...). `load_trigger` compiles a folder; `write_trigger` does the reverse.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
import yaml
from jsonschema import Draft202012Validator

SPEC_DIR = Path(__file__).resolve().parents[2] / "spec"
TRIGGER_FILE, RULES_FILE, VERIFICATION_FILE, SAMPLES_DIR = "TRIGGER.md", "rules.yaml", "VERIFICATION.md", "samples"
REQUIRED_SECTIONS = ("What it observes", "How it decides", "False positives", "Known failures")
DERIVED_METHODS = ("absence", "combination")
_validators: dict[str, Draft202012Validator] = {}
_FM = re.compile(r"\A---\r?\n(.*?)\r?\n---\r?\n?(.*)\Z", re.S)


class TriggerFormatError(ValueError):
    pass


def _validator(name: str) -> Draft202012Validator:
    if name not in _validators:
        _validators[name] = Draft202012Validator(json.loads((SPEC_DIR / name).read_text()))
    return _validators[name]


def _schema(name: str, doc, label: str) -> list[str]:
    out = []
    for err in sorted(_validator(name).iter_errors(doc), key=lambda e: list(e.absolute_path)):
        where = ".".join(str(p) for p in err.absolute_path) or "(root)"
        out.append(f"{label}: {where}: {err.message}")
    return out


def load_yaml(path) -> dict:
    return yaml.safe_load(Path(path).read_text())


# ------------------------------------------------------------------ frontmatter and prose
def split_frontmatter(text: str) -> tuple[dict, str]:
    m = _FM.match(text)
    if not m:
        raise TriggerFormatError("no YAML frontmatter (the file must start with a line '---', the YAML, then a line '---')")
    fm = yaml.safe_load(m.group(1))
    if not isinstance(fm, dict):
        raise TriggerFormatError("frontmatter must be a YAML mapping")
    return fm, m.group(2)


def join_frontmatter(fm: dict, body: str) -> str:
    return "---\n" + yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=1000) + "---\n" + body


def sections(body: str) -> dict[str, str]:
    """`## Heading` -> text under it (until the next `## `)."""
    out, current, buf = {}, None, []
    for line in body.splitlines():
        if line.startswith("## "):
            if current is not None:
                out[current] = "\n".join(buf).strip()
            current, buf = line[3:].strip(), []
        elif current is not None:
            buf.append(line)
    if current is not None:
        out[current] = "\n".join(buf).strip()
    return out


def bullets(text: str) -> list[str]:
    items: list[str] = []
    for line in text.splitlines():
        if line.startswith("- "):
            items.append(line[2:].strip())
        elif line.startswith("  ") and items and line.strip():
            items[-1] += " " + line.strip()
    return items


def _title(body: str, fallback: str) -> str:
    m = re.search(r"^# (.+)$", body, re.M)
    return m.group(1).strip() if m else fallback


# ------------------------------------------------------------------ loading
def trigger_dir(path) -> Path:
    path = Path(path)
    return path.parent if path.name == TRIGGER_FILE else path


def samples_dir(path) -> Path:
    return trigger_dir(path) / SAMPLES_DIR


def _draft_evidence(rules: dict) -> list[str]:
    prov = {s.get("provenance") for s in (rules.get("samples") or {}).get("items", [])}
    ev = []
    if prov & {"synthetic", "sanitised"}:
        ev.append("synthetic_samples")
    if "public" in prov:
        ev.append("public_samples")
    return ev or ["synthetic_samples"]


def load_trigger(path) -> dict:
    """Compile a Trigger folder (or its TRIGGER.md) into one dict. Raises TriggerFormatError on unreadable files;
    use folder_problems() for a full validation report."""
    folder = trigger_dir(path)
    tfile = folder / TRIGGER_FILE
    if not tfile.is_file():
        raise TriggerFormatError(f"{folder}: no {TRIGGER_FILE}")
    fm, body = split_frontmatter(tfile.read_text())
    rfile = folder / RULES_FILE
    if not rfile.is_file():
        raise TriggerFormatError(f"{folder}: no {RULES_FILE}")
    rules = yaml.safe_load(rfile.read_text()) or {}
    compiled = {"spec_version": rules.get("spec_version", 1), "id": fm.get("name"), "title": _title(body, fm.get("name", "")),
                "description": fm.get("description"), "source": fm.get("source")}
    if fm.get("tags"):
        compiled["tags"] = fm["tags"]
    for key, value in rules.items():
        if key not in ("spec_version", "action"):
            compiled[key] = value
    action = {"kind": "skill", "skill": fm["action"]["skill"]} if (fm.get("action") or {}).get("skill") else {"kind": "notify"}
    action.update({k: v for k, v in (rules.get("action") or {"read_only": True}).items()})
    compiled["action"] = action
    status = fm.get("status", "draft")
    known = bullets(sections(body).get("Known failures", ""))
    vfile = folder / VERIFICATION_FILE
    if vfile.is_file():
        vfm, _ = split_frontmatter(vfile.read_text())
        compiled["verification"] = {"status": status, "last_verified": vfm.get("last_verified"), "verifier": vfm.get("verifier"),
                                    "evidence": vfm.get("evidence", []), "known_failures": known}
    else:
        compiled["verification"] = {"status": status, "last_verified": None, "verifier": None,
                                    "evidence": _draft_evidence(rules), "known_failures": known}
    return compiled


def find_triggers(root) -> list[Path]:
    root = Path(root)
    if (root / TRIGGER_FILE).is_file() or root.name == TRIGGER_FILE:
        return [trigger_dir(root)]
    return sorted(p.parent for p in root.rglob(TRIGGER_FILE))


# ------------------------------------------------------------------ writing (migration, tests, generators)
_OPS = {"equals": "equals", "not_equals": "does not equal", "contains": "contains", "icontains": "contains (any case)",
        "regex": "matches the pattern", "in": "is one of", "gt": "is greater than", "lt": "is less than"}


def describe_rule(rule, depth: int = 0) -> list[str]:
    """Plain-English rendering of a rule tree, one bullet line per leaf."""
    pad = "  " * depth
    if rule is None:
        return []
    if "all" in rule or "any" in rule:
        kind = "all" if "all" in rule else "any"
        head = f"{pad}- {'all' if kind == 'all' else 'at least one'} of:"
        return [head] + [line for r in rule[kind] for line in describe_rule(r, depth + 1)]
    if "not" in rule:
        inner = describe_rule(rule["not"], depth + 1)
        return [f"{pad}- NOT:"] + inner
    if rule["op"] == "exists":
        return [f"{pad}- `{rule['field']}` is present"]
    return [f"{pad}- `{rule['field']}` {_OPS.get(rule['op'], rule['op'])} `{rule.get('value')}`"]


_METHOD_PROSE = {
    "email_message": "Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.",
    "feed_item": "Entries of an RSS or Atom feed at `{url}`. Each entry is one Item (title, summary, link, guid, published time).",
    "json_item": "Elements of a JSON list at `{url}`. Each element is one Item; its `{id}` is the id.",
    "list_diff": "The rows of a list at `{url}`. A row whose id has not been seen before is one Item; removed or reordered rows are not.",
    "content_hash": "The normalised text of `{url}`. A change of that text (after the ignore rules) is one Item.",
    "absence": "Events emitted by other triggers. It fires when an expected Event does not arrive in time.",
    "combination": "Events emitted by other triggers. It fires when two related Events occur together (or one without the other) within a window.",
}


def render_body(compiled: dict) -> str:
    try:
        return _render_body(compiled)
    except (KeyError, TypeError, AttributeError):  # an invalid trigger (tests, drafts) still gets a body; validation reports the cause
        title = compiled.get("title") or compiled.get("id", "trigger")
        return (f"\n# {title}\n\n## What it observes\n\n{compiled.get('description', '')}\n\n## How it decides\n\nSee `{RULES_FILE}`.\n\n"
                "## False positives\n\nSee the negative samples.\n\n## Known failures\n\nNone recorded yet.\n")


def _render_body(compiled: dict) -> str:
    obs = compiled["observe"]
    url = obs.get("url_template", "")
    observes = _METHOD_PROSE.get(obs["method"], obs["method"]).format(url=url, id=obs.get("id_field", "id"))
    observes = (compiled.get("description") or "").strip() + "\n\n" + observes
    if obs["method"] in DERIVED_METHODS:
        decides = _derived_prose(obs)
    else:
        m = compiled["match"]
        lines = []
        if m.get("prefilter"):
            lines += ["A cheap pre-filter runs first; an Item must pass it:", ""] + describe_rule(m["prefilter"]) + [""]
        lines += [f"Rule version {m['version']} (in `{RULES_FILE}`) fires when:", ""] + describe_rule(m["rules"])
        if m.get("extract"):
            lines += ["", "Fields extracted for the Event: " + ", ".join(f"`{k}`" for k in m["extract"]) + "."]
        decides = "\n".join(lines)
    negatives = [s for s in (compiled.get("samples") or {}).get("items", []) if s["expect"] == "no_match"]
    fp = "Near misses it must stay silent on (each is a negative sample):\n\n" + "\n".join(f"- {s['why']} (`samples/{s['file']}`)" for s in negatives)
    known = compiled.get("verification", {}).get("known_failures") or []
    kf = "\n".join(f"- {k}" for k in known) if known else "None recorded yet."
    title = compiled.get("title") or compiled["id"]
    return (f"\n# {title}\n\n## What it observes\n\n{observes}\n\n## How it decides\n\n{decides}\n\n"
            f"## False positives\n\n{fp}\n\n## Known failures\n\n{kf}\n")


def _derived_prose(obs: dict) -> str:
    if obs["method"] == "absence":
        if obs.get("mode") == "heartbeat":
            return f"It expects a `{obs['expect_event_type']}` Event every {obs['every']} (grace {obs.get('grace', 'none')}). When the newest one is older than that, it fires once for the missed period."
        return (f"After a `{obs['anchor_event_type']}` Event, it waits {obs['within']} for a `{obs['expect_event_type']}` Event with the same "
                f"`{obs['correlate_on']}`. If none arrives in time, it fires once for that anchor.")
    a, b = obs["a"], obs["b"]
    corr = obs.get("correlate_on") or f"{obs['correlate']['a']} = {obs['correlate']['b']}"
    verb = "and" if obs["mode"] == "a_and_b" else "and NOT"
    return f"It fires on a `{a['event_type']}` Event {verb} a `{b['event_type']}` Event within {obs['within']}, correlated on `{corr}`."


def write_trigger(compiled: dict, folder, body: str | None = None, verification_body: str | None = None) -> Path:
    """Write a compiled Trigger as a folder (samples are written by the caller under folder/samples)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    action = dict(compiled.get("action") or {"kind": "notify", "read_only": True})
    kind, skill = action.pop("kind", "notify"), action.pop("skill", None)
    fm = {k: v for k, v in (("name", compiled.get("id")), ("description", compiled.get("description")), ("source", compiled.get("source"))) if v is not None}
    if kind == "skill" and skill:
        fm["action"] = {"skill": skill}
    v = compiled.get("verification") or {"status": "draft"}
    if v.get("status", "draft") != "draft":
        fm["status"] = v["status"]
    if compiled.get("tags"):
        fm["tags"] = compiled["tags"]
    (folder / TRIGGER_FILE).write_text(join_frontmatter(fm, body if body is not None else render_body(compiled)))
    rules = {"spec_version": compiled.get("spec_version", 1)}
    skip = {"spec_version", "id", "title", "description", "source", "tags", "verification", "action"}
    for key, value in compiled.items():
        if key not in skip:
            rules[key] = value
    rules["action"] = action
    order = ["spec_version", "observe", "match", "match_history", "event", "action", "schedule", "polite", "health", "llm_gate", "alternatives", "samples"]
    rules = {k: rules[k] for k in order if k in rules} | {k: v2 for k, v2 in rules.items() if k not in order}
    (folder / RULES_FILE).write_text(yaml.safe_dump(rules, sort_keys=False, allow_unicode=True, width=1000))
    if v.get("status", "draft") != "draft":
        vfm = {"last_verified": v.get("last_verified"), "verifier": v.get("verifier"), "evidence": v.get("evidence", [])}
        (folder / VERIFICATION_FILE).write_text(join_frontmatter(vfm, verification_body or "\nNo details recorded.\n"))
    return folder


# ------------------------------------------------------------------ validation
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


def _regex_problems(rules: dict) -> list[str]:
    out = []
    blocks = [("match", rules.get("match"))] + [(f"match_history[v{h.get('version')}]", h) for h in rules.get("match_history", [])]
    for label, block in blocks:
        if not block:
            continue
        for key in ("prefilter", "rules"):
            for where, leaf in _walk_rule(block.get(key), f"{label}.{key}"):
                if leaf.get("op") == "regex":
                    try:
                        re.compile(leaf["value"])
                    except re.error as e:
                        out.append(f"{RULES_FILE}: {where}: invalid regex {leaf['value']!r}: {e}")
        for name, ex in (block.get("extract") or {}).items():
            try:
                re.compile(ex["regex"])
            except re.error as e:
                out.append(f"{RULES_FILE}: {label}.extract.{name}: invalid regex {ex['regex']!r}: {e}")
    obs = rules.get("observe") or {}

    def rx(label, pattern):
        try:
            return re.compile(pattern)
        except re.error as e:
            out.append(f"{RULES_FILE}: observe.{label}: invalid regex {pattern!r}: {e}")

    if obs.get("method") == "list_diff" and obs.get("format", "regex") == "regex" and "item_regex" in obs:
        compiled = rx("item_regex", obs["item_regex"])
        if compiled and obs.get("id_group", "id") not in compiled.groupindex:
            out.append(f"{RULES_FILE}: observe.id_group {obs.get('id_group', 'id')!r} is not a named group of item_regex")
    if obs.get("method") == "content_hash":
        if obs.get("region_regex"):
            rx("region_regex", obs["region_regex"])
        for i, pattern in enumerate(obs.get("ignore", [])):
            rx(f"ignore[{i}]", pattern)
        if obs.get("number"):
            rx("number.regex", obs["number"]["regex"])
    return out


def folder_problems(path) -> list[str]:
    """Every way the folder departs from SPEC.md. Empty list = valid."""
    folder = trigger_dir(path)
    out: list[str] = []
    tfile = folder / TRIGGER_FILE
    if not tfile.is_file():
        return [f"{TRIGGER_FILE} is missing"]
    try:
        fm, body = split_frontmatter(tfile.read_text())
    except (TriggerFormatError, yaml.YAMLError) as e:
        return [f"{TRIGGER_FILE}: {e}"]
    out += _schema("trigger.schema.json", fm, f"{TRIGGER_FILE} frontmatter")
    if fm.get("name") and fm["name"] != folder.name:
        out.append(f"{TRIGGER_FILE}: name {fm['name']!r} must equal the folder name {folder.name!r}")
    secs = sections(body)
    for heading in REQUIRED_SECTIONS:
        if not secs.get(heading):
            out.append(f"{TRIGGER_FILE}: body needs a non-empty '## {heading}' section")

    rfile = folder / RULES_FILE
    if not rfile.is_file():
        return out + [f"{RULES_FILE} is missing"]
    try:
        rules = yaml.safe_load(rfile.read_text()) or {}
    except yaml.YAMLError as e:
        return out + [f"{RULES_FILE}: not valid YAML: {e}"]
    schema_out = _schema("rules.schema.json", rules, RULES_FILE)
    out += schema_out
    if schema_out:
        return out
    out += _regex_problems(rules)

    method = rules["observe"]["method"]
    if (method in DERIVED_METHODS) != (fm.get("source") == "derived"):
        out.append(f"source must be 'derived' exactly when observe.method is absence or combination (source {fm.get('source')!r}, method {method!r})")
    if (rules.get("action") or {}).get("prompt") and not (fm.get("action") or {}).get("skill"):
        out.append(f"{RULES_FILE}: action.prompt needs a skill named in {TRIGGER_FILE} (action.skill)")

    sdir = folder / SAMPLES_DIR
    items = rules["samples"]["items"]
    listed = {s["file"] for s in items}
    for s in items:
        want = "positive/" if s["expect"] == "match" else "negative/"
        if not s["file"].startswith(want):
            out.append(f"sample {s['file']}: expect {s['expect']!r} samples belong under samples/{want}")
        if not (sdir / s["file"]).is_file():
            out.append(f"sample {s['file']}: missing on disk")
    if sdir.is_dir():
        for f in sorted(p for p in sdir.rglob("*") if p.is_file()):
            rel = f.relative_to(sdir).as_posix()
            if rel not in listed:
                out.append(f"sample {rel}: on disk but not listed in {RULES_FILE} samples.items")
    expects = {s["expect"] for s in items}
    if "match" not in expects:
        out.append("samples: need at least one positive sample")
    if "no_match" not in expects:
        out.append("samples: need at least one negative sample")

    status = fm.get("status", "draft")
    vfile = folder / VERIFICATION_FILE
    if status != "draft":
        if not vfile.is_file():
            out.append(f"status {status!r} needs a {VERIFICATION_FILE} record")
        else:
            try:
                vfm, vbody = split_frontmatter(vfile.read_text())
            except (TriggerFormatError, yaml.YAMLError) as e:
                return out + [f"{VERIFICATION_FILE}: {e}"]
            vfm = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in vfm.items()}
            out += _schema("verification.schema.json", vfm, f"{VERIFICATION_FILE} frontmatter")
            if status == "verified" and "live_observed" not in (vfm.get("evidence") or []):
                out.append(f"{VERIFICATION_FILE}: status 'verified' requires 'live_observed' in evidence (samples alone only support draft)")
            if not vbody.strip():
                out.append(f"{VERIFICATION_FILE}: body must say what was observed")
    return out


def collection_problems(root) -> dict[Path, list[str]]:
    """folder_problems for every Trigger under root, plus collection conventions: the parent directory is the
    source, and names are unique."""
    results: dict[Path, list[str]] = {}
    seen: dict[str, Path] = {}
    folders = find_triggers(root)
    single = len(folders) == 1 and trigger_dir(root) == folders[0]
    for folder in folders:
        probs = folder_problems(folder)
        if not single and (folder / TRIGGER_FILE).is_file():
            try:
                fm, _ = split_frontmatter((folder / TRIGGER_FILE).read_text())
            except (TriggerFormatError, yaml.YAMLError):
                fm = {}
            if fm.get("source") and folder.parent.name != fm["source"] and Path(root).resolve() != folder.parent.resolve():
                probs.append(f"collection: folder sits under {folder.parent.name!r}/ but source is {fm['source']!r}")
            name = fm.get("name")
            if name in seen:
                probs.append(f"collection: name {name!r} also used by {seen[name]}")
            elif name:
                seen[name] = folder
        results[folder] = probs
    return results
