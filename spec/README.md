# Trigger format reference (spec_version 1)

The short, normative version is [SPEC.md](../SPEC.md). This page is the detailed reference for `rules.yaml`. Schemas: [`trigger.schema.json`](trigger.schema.json) (TRIGGER.md frontmatter), [`rules.schema.json`](rules.schema.json) (rules.yaml), [`verification.schema.json`](verification.schema.json) (VERIFICATION.md frontmatter). Vocabulary: [GLOSSARY.md](../GLOSSARY.md). Decisions: [docs/adr](../docs/adr).

Layout in this collection: `triggers/<source>/<name>/` holding `TRIGGER.md`, `rules.yaml`, `samples/{positive,negative}/` and, for anything not `draft`, `VERIFICATION.md`.

## The compiled trigger

Consumers usually merge the files into one object. The reference loader (`triggerkit.spec.load_trigger`) produces: `id` (= `name`), `title` (the body's first `# ` heading), `description`, `source`, `tags`, everything in `rules.yaml`, `action` (`kind: skill` and `skill` when TRIGGER.md names `action.skill`, else `kind: notify`, merged with `rules.yaml` `action`), and `verification` (`status` from TRIGGER.md, `last_verified` / `verifier` / `evidence` from VERIFICATION.md, `known_failures` from the bullets under `## Known failures`).

## rules.yaml anatomy

```yaml
spec_version: 1                    # optional
observe: {method: email_message}   # exactly one Observation Method (ADR 0005)
match:                             # Match Rules, versioned
  version: 1
  prefilter: <rule>                # cheap; Match Rate is measured over Items that pass it
  rules: <rule>
  extract: {name: {from: field, regex: '...', group: 1, required: false}}
match_history: [...]               # retired Rule Versions, newest first, with reason
event: {type: recruiting.interview_invite, summary: 'text {extracted_or_item_field}', fields: [subject]}
action: {prompt: '...', read_only: true, max_interruptions_per_day: 8}   # the skill itself is named in TRIGGER.md
schedule: {interval: PT5M, jitter: 0.2, backoff_factor: 2, max_interval: PT1H}
polite: {min_interval: PT1M}       # web Sources: floor for any polling (the reference fetcher also enforces its own per-host spacing)
health: {baseline_match_rate: 0.3, min_window_items: 8, drift_ratio: 0.4, confirm_windows: 2, max_attempts: 3, expected_silence: P14D}
llm_gate: {classify: '...'}        # optional, for Consumers; not executed by the reference runtime
samples: {public_sender_domains: [...], items: [{file, expect, provenance, why, fields, expect_by_version}]}
```

### Observation Methods and the Fallback Ladder

| Tier | `observe.method` | Notes |
|---|---|---|
| 1 | `native_event` | Source pushes events (webhook). Schema slot reserved; no Trigger in this draft. |
| 2 | `email_message` | Mail sent to a mailbox the Consumer can read. Item fields: `from`, `from_addr`, `from_domain`, `to`, `subject`, `message_id`, `list_id`, `has_list_unsubscribe`, `in_reply_to`, `body`. |
| 3 | `feed_item` | A whole RSS 2.0 or Atom feed, one Item per `<item>` / `<entry>`. Fields: `title`, `link`, `summary` (description, summary or content), `categories` (text or Atom `term`). Item id is the guid / Atom `id` (else the link); time is `pubDate` / `published` (else `updated`, else the observation time). Needs `url_template`. Optional `baseline_first_run: true` records the feed position on the first run and emits nothing. DOCTYPE and entity declarations are refused. |
| 3 | `json_item` | One element of a JSON list API. Fields are the object's own keys; `id_field` and `time_field` name the id and time. |
| 4 | `list_diff` | New ids on a list page that has no feed. Needs `url_template` and, in the default `format: regex`, `item_regex` (named groups become Item fields; `id_group`, default `id`, names the row id). With `format: json` the rows are the elements of a JSON list instead: `array_path` (dotted, default the document root) locates the list, `id_field` names the row id, and the whole object is the Item (nested values are reachable as `location.name`). The Cursor is the set of ids ever seen (`max_ids`, default 1000), so removed rows never fire and returning rows are not new. `baseline_first_run` defaults to true. A page that matches no rows is a source error, never "everything was removed". |
| 5 | `content_hash` | Change of a page region. Needs `url_template`; `region_regex` (group 1 else whole match) limits the text; `ignore` is a list of regexes removed before hashing (timestamps, counters). Scripts, styles, tags, entities and whitespace are normalised away. Optional `number: {regex, group}` extracts a number. On change one Item has fields `changed`, `hash`, `previous_hash`, `text` (first 2000 characters), and, with `number`, `number`, `previous_number`, `number_delta`, `number_delta_pct`, so a rule such as `{field: number, op: lt, value: 100}` is a threshold. The Item id embeds the observation time, so flipping back to an earlier version is a new Event. The first run is a baseline. A region that stops matching is a source error. |
| 6 | `browser` | Reserved. Least reliable. |
| derived | `absence` | Observes Events, not a Source. `mode: anchor` (default): needs `anchor_event_type`, `expect_event_type`, `correlate_on`, `within`. `mode: heartbeat`: needs `expect_event_type` and `every`, optional `grace`; fires when no expected Event has been seen for `every + grace`, once per lapse (counting starts at the Trigger's first run if none was ever seen). Its `source` must be `derived`, and it has no `match` block. |
| derived | `combination` | Observes Events, not a Source. Needs `mode`, `within`, `a` and `b` (each `{event_type, where?}`, where `where` is a rule over the Event's fields) and a correlation: `correlate_on: field` or `correlate: {a: field_in_A, b: field_in_B}`. `a_and_b` fires when an A and a B with equal, non-empty correlation values were observed within `within` of each other (`order: any` default, or `a_first`); the earliest such B pairs with each A. The Event time is the later of the two. `a_and_not_b` fires once `within` has elapsed after an A that has no B (same correlation value, between A and A + `within`). Same `source: derived` and no-`match` rules as absence. Output fields: `correlation`, `a_id`, `a_time`, `a_<field>` for each field of A, and for `a_and_b` also `b_id`, `b_time`, `b_<field>`. |

Derived Triggers (absence and combination) see only the fields an upstream Trigger lists in its `event.fields` (or extracts), so an upstream Trigger must export every correlation key. `within` is measured between Event observation times.

A Trigger names one method (ADR 0005). Alternatives for the same real-world event are separate Triggers sharing an `event.type`, linked with `alternatives:`.

### Match Rules

A rule is a leaf `{field, op, value}`, or `{all: [rule...]}`, `{any: [rule...]}`, `{not: rule}`. Fields are Item fields, dotted for nested JSON. A missing field makes a leaf false (except `exists`). Operators: `equals`, `not_equals`, `contains`, `icontains`, `regex` (Python `re.search`; put `(?i)` inline for case-insensitive), `in`, `exists`, `gt`, `lt`. Extraction copies one regex capture group into a named field; with `required: true` a failed extraction means no match.

### The Event

Every firing becomes `{source, account, type, id, time, fields, raw_ref}`. `id` and `time` come from the Item (email Message-ID and Date; feed guid and pubDate; JSON `id_field` and `time_field`). `fields` holds extracted values, any names listed in `event.fields`, and `summary`. The Dedupe Key is (trigger, source, id); delivery is at-least-once; the Event, its outbox row and the Cursor commit together.

### Samples

Each `samples.items[]` entry names one file under the Trigger's `samples/` directory (`positive/...` for `expect: match`, `negative/...` for `expect: no_match`):

- `expect`: `match` or `no_match` for the current Rule Version. `fields` lists extracted values a match must produce.
- `provenance`: `public`, `synthetic` or `sanitised`. Never raw private data.
- `why`: one line. For negatives, prefer near misses from the same Source.
- `expect_by_version`: `{"1": no_match, "2": match}`, what an older Rule Version did with this Sample. This documents Drift and is what a Backtest replays.
- Feed Samples are whole RSS/Atom files; a Sample matches when any entry matches.
- `list_diff` and `content_hash` Samples are `.snap` files: a `--- previous ---` section and a `--- current ---` section, each a page body. The tester feeds both through the real adapter (baseline from `previous`, then diff against `current`); the Sample matches when the resulting Item(s) match.
- Absence and combination Samples are JSON timelines `{now, since?, events: [...]}`; `since` is the Trigger's start time for heartbeat absence. A `match` means the trigger fires. `fields` may name any field of the fired Event.
- For non-derived Triggers `fields` names an extracted field or, failing that, an Item field.

### Verification

`status` lives in TRIGGER.md (default `draft`). Anything else needs VERIFICATION.md; `verified` requires `evidence` to include `live_observed`, plus `last_verified` and `verifier`. Samples alone support only `draft`. Every trigger states honestly what it will miss under `## Known failures`.

## Checks

`python -m tools.validate` applies the SPEC.md validation rules (schemas, name = folder, body sections, regexes compile including `item_regex`, `region_regex`, `ignore`, `number.regex`, `id_group` is a named group of `item_regex`, samples index, derived/source and skill/prompt consistency, verification record) plus the collection conventions (parent directory = `source`, unique names). `python -m tools.sample_tester` runs the same validation and then the samples: the privacy lint (only reserved example domains, or domains listed in `samples.public_sender_domains`, may appear as email addresses), every sample behaves as declared, and `expect_by_version` claims are executed against the retained Rule Versions.

## Versioning

`spec_version: 1` is a draft. Breaking changes bump it and keep the old schema readable for at least one release.


### Web triggers: `url_template` and `params`

A web Trigger's `observe.url_template` may contain `{placeholders}` filled from `observe.params` (override per instance in the scheduler config or with `--param`). Values may not contain whitespace or control characters and the result must be an http or https URL. Shipped triggers default `params` to the public instance they were verified on; point them at your own. A consumer fetching these URLs should do so politely: identify itself, honour robots.txt, use conditional requests, space requests per host, and treat a CAPTCHA or bot-challenge page as a failure rather than something to defeat. The reference implementation is `runtime/triggerkit/http.py`.
