# Trigger format (spec_version 1)

A Trigger is one YAML file validated by [`trigger.schema.json`](trigger.schema.json) plus the extra checks the sample tester adds (listed at the end). Vocabulary: [GLOSSARY.md](../GLOSSARY.md). Decisions: [docs/adr](../docs/adr).

Layout: `triggers/<source>/<id>.yaml`, Samples in `triggers/<source>/<id>.samples/{positive,negative}/`. `<id>` is kebab-case and equals the `id` field. `<source>` is `email`, `github`, `statuspage` or `derived`, and equals the `source` field.

## Anatomy

```yaml
spec_version: 1
id: recruiter-interview-invite
title: ...
description: ...
source: email                      # family; also the directory
observe: {method: email_message}   # exactly one Observation Method (ADR 0005)
match:                             # Match Rules, versioned
  version: 1
  prefilter: <rule>                # cheap; Match Rate is measured over Items that pass it
  rules: <rule>
  extract: {name: {from: field, regex: '...', group: 1, required: false}}
match_history: [...]               # retired Rule Versions, newest first, with reason
event: {type: recruiting.interview_invite, summary: 'text {extracted_or_item_field}', fields: [subject]}
action: {kind: notify | skill, skill: name, prompt: '...', read_only: true, max_interruptions_per_day: 8}
schedule: {interval: PT5M, jitter: 0.2, backoff_factor: 2, max_interval: PT1H}
polite: {min_interval: PT1M}       # web Sources: floor for any polling
health: {baseline_match_rate: 0.3, min_window_items: 8, drift_ratio: 0.4, confirm_windows: 2, max_attempts: 3, expected_silence: P14D}
llm_gate: {classify: '...'}        # optional, for Consumers; not executed by the reference runtime
samples: {public_sender_domains: [...], items: [{file, expect, provenance, why, fields, expect_by_version}]}
verification: {status: draft|verified|stale|broken, last_verified, verifier, evidence: [...], known_failures: [...]}
```

### Observation Methods and the Fallback Ladder

| Tier | `observe.method` | Notes |
|---|---|---|
| 1 | `native_event` | Source pushes events (webhook). Schema slot reserved; no Trigger in this draft. |
| 2 | `email_message` | Mail sent to a mailbox the Consumer can read. Item fields: `from`, `from_addr`, `from_domain`, `to`, `subject`, `message_id`, `list_id`, `has_list_unsubscribe`, `in_reply_to`, `body`. |
| 3 | `feed_item` | One RSS `<item>` / Atom `<entry>`. Fields: `title`, `link`, `summary`, `categories`. Needs `url_template`. |
| 3 | `json_item` | One element of a JSON list API. Fields are the object's own keys; `id_field` and `time_field` name the id and time. |
| 4 | `list_diff` | Reserved. New ids on a list page. |
| 5 | `content_hash` | Reserved. Hash of a selected region. |
| 6 | `browser` | Reserved. Least reliable. |
| derived | `absence` | Observes Events, not a Source. Needs `anchor_event_type`, `expect_event_type`, `correlate_on`, `within`. Its `source` must be `derived`, and it has no `match` block. |

A Trigger names one method (ADR 0005). Alternatives for the same real-world event are separate Triggers sharing an `event.type`, linked with `alternatives:`.

### Match Rules

A rule is a leaf `{field, op, value}`, or `{all: [rule...]}`, `{any: [rule...]}`, `{not: rule}`. Fields are Item fields, dotted for nested JSON. A missing field makes a leaf false (except `exists`). Operators: `equals`, `not_equals`, `contains`, `icontains`, `regex` (Python `re.search`; put `(?i)` inline for case-insensitive), `in`, `exists`, `gt`, `lt`. Extraction copies one regex capture group into a named field; with `required: true` a failed extraction means no match.

### The Event

Every firing becomes `{source, account, type, id, time, fields, raw_ref}`. `id` and `time` come from the Item (email Message-ID and Date; feed guid and pubDate; JSON `id_field` and `time_field`). `fields` holds extracted values, any names listed in `event.fields`, and `summary`. The Dedupe Key is (trigger, source, id); delivery is at-least-once; the Event, its outbox row and the Cursor commit together.

### Samples

Each `samples.items[]` entry names one file under the Trigger's `.samples/` directory:

- `expect`: `match` or `no_match` for the current Rule Version. `fields` lists extracted values a match must produce.
- `provenance`: `public`, `synthetic` or `sanitised`. Never raw private data.
- `why`: one line. For negatives, prefer near misses from the same Source.
- `expect_by_version`: `{"1": no_match, "2": match}`, what an older Rule Version did with this Sample. This documents Drift and is what a Backtest replays.
- Absence Samples are JSON timelines `{now, events: [...]}`; a `match` means the absence fires.

### Verification

`status: verified` requires `evidence` to include `live_observed`, plus `last_verified` and `verifier`. Samples alone support only `draft`. `known_failures` is mandatory (it may be empty) and is where a Trigger states honestly what it will miss.

## Extra checks beyond the JSON Schema (sample tester)

id equals the file name; directory equals `source`; every listed Sample exists and every file in `.samples/` is listed; at least one positive and one negative; regexes compile; verification honesty rule above; the privacy lint (only reserved example domains, or domains the Trigger lists in `samples.public_sender_domains`, may appear as email addresses in any Sample); `expect_by_version` claims are executed against the retained Rule Versions.

## Versioning

`spec_version: 1` is a draft. Breaking changes bump it and keep the old schema readable for at least one release.
