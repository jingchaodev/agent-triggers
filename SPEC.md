# Trigger specification (spec_version 1)

A **trigger** says *when* an agent should wake up: what to observe, which observations count, and what event to emit. It is the counterpart of a skill, which says *how* to do something. A trigger is a folder of plain files. No code.

## Folder layout

```
my-trigger/
├── TRIGGER.md          required: frontmatter + natural-language description
├── rules.yaml          required: the executable rule and the sample index
├── samples/
│   ├── positive/       required: at least one input the trigger must fire on
│   └── negative/       required: at least one near miss it must ignore
└── VERIFICATION.md     required when status is not draft
```

## TRIGGER.md

YAML frontmatter, then Markdown.

```markdown
---
name: parcel-delivery-exception
description: Fires on carrier email reporting a delivery delay, failed attempt or return to sender. Useful for anyone waiting on a parcel.
source: email
---

# Parcel delivery exception

## What it observes
## How it decides
## False positives
## Known failures
```

| Field | Required | Rules |
|---|---|---|
| `name` | yes | 1-64 chars, lowercase `a-z`, `0-9` and single hyphens; must equal the folder name |
| `description` | yes | 20-1024 chars; says when the trigger fires and who it is useful for. Agents read only this to decide whether to load the rest |
| `source` | yes | what is observed, lowercase kebab: `email`, `feed`, `github`, `statuspage`, `web`, ... `derived` means the trigger observes other triggers' events |
| `action.skill` | no | name of the skill to run when it fires. Without it the event is a notification |
| `status` | no | `draft` (default), `verified`, `stale` or `broken` |
| `tags` | no | list of lowercase kebab strings |
| `metadata` | no | free-form map for tools; validators ignore it |

No other frontmatter keys are allowed. The body must contain non-empty `## What it observes`, `## How it decides`, `## False positives` and `## Known failures` sections, written for a person: what is watched, how the decision is made, what a near miss looks like, and what the trigger will get wrong.

## rules.yaml

The machine-readable part, validated by [`spec/rules.schema.json`](spec/rules.schema.json):

```yaml
observe: {method: email_message}          # one of: email_message, feed_item, json_item, list_diff, content_hash, absence, combination
match:                                    # omitted for absence and combination
  version: 1
  rules: {field: subject, op: regex, value: '(?i)delivery (exception|delayed)'}
event: {type: shipping.delivery_exception, summary: 'Delivery problem: {subject}'}
samples:
  items:
    - {file: positive/delay.eml, expect: match, provenance: synthetic, why: 'carrier reports a delay'}
    - {file: negative/delivered.eml, expect: no_match, provenance: synthetic, why: 'delivered notice (near miss)'}
```

Optional: `match.prefilter`, `match.extract`, `match_history` (retired rule versions), `event.fields`, `action` (`read_only: true`, `prompt`, `max_interruptions_per_day`), `schedule`, `polite`, `health`, `llm_gate`, `alternatives`, `spec_version`. Rules are leaves `{field, op, value}` (`exists`, `equals`, `not_equals`, `contains`, `icontains`, `regex`, `in`, `gt`, `lt`) combined with `all`, `any` and `not`. Details: [spec/README.md](spec/README.md).

## VERIFICATION.md

Frontmatter `last_verified` (YYYY-MM-DD), `verifier`, `evidence` (any of `synthetic_samples`, `public_samples`, `live_observed`), optional `report`; the body says what was observed on the real source and what was only simulated.

## Validation rules

A folder is valid when:

1. `TRIGGER.md` exists, starts with YAML frontmatter, and the frontmatter matches [`spec/trigger.schema.json`](spec/trigger.schema.json); `name` equals the folder name.
2. The body has the four sections above, each non-empty.
3. `rules.yaml` exists and matches `spec/rules.schema.json`; every regex compiles.
4. `source` is `derived` exactly when `observe.method` is `absence` or `combination`. `action.prompt` requires `action.skill`.
5. Every sample listed in `rules.yaml` exists, every file under `samples/` is listed, `expect: match` files are under `positive/` and `expect: no_match` files under `negative/`, and there is at least one of each.
6. If `status` is not `draft`, `VERIFICATION.md` exists and matches [`spec/verification.schema.json`](spec/verification.schema.json); `verified` requires `live_observed` evidence.

Collections may add conventions. This repository also requires the parent directory to equal `source`, unique names, samples free of real email addresses, and that every sample behaves as declared (`python -m tools.sample_tester`).

## Progressive disclosure

An agent lists triggers by reading only `name` and `description`. It opens the `TRIGGER.md` body to explain a trigger, `rules.yaml` to run it, and `samples/` and `VERIFICATION.md` to test or trust it.

## Not part of the spec

The Python runtime in `runtime/triggerkit/` (fetcher, Gmail adapter, scheduler, SQLite state) is a reference implementation. Any agent may run triggers its own way, as long as it reads these files the same way.

Check a folder or a whole collection with `python -m tools.validate <path>`.
