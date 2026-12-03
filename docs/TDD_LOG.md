# TDD log

Built with the `tdd` skill: vertical slices, one test then minimal code. Each entry: the behaviour, the red result, the green result. Seams are listed in docs/design/MODULES.md (agreed-by-default; see OPEN_QUESTIONS Q10).

## Slice 1: a Trigger with a missing required field is reported by field name (seam: sample tester)
- RED: `ModuleNotFoundError: No module named 'tools.sample_tester'` (collection error, 1 error).
- GREEN: schema validation via the Trigger schema; `1 passed`.

## Slice 2: samples are run; a missed positive and a false alarm are each reported by file name
- RED: `2 failed, 2 passed` (missed positive and false alarm not reported; the samples were not run).
- GREEN: `match.evaluate` (pure) + `.eml` Item parsing + tester loop; `4 passed`.

## Slice 3: extracted fields must equal the Sample's declared expectation
- RED: `1 failed, 4 passed`. GREEN: field comparison added; `5 passed`.

## Slice 4: privacy lint, a Sample containing a non-reserved email address fails (ADR 0002)
- RED: `2 failed, 5 passed`. GREEN: address lint with reserved-domain and per-trigger public-domain allowlist; `7 passed`.

## Slice 5: collection hygiene: orphan/missing sample files, id vs file name, directory vs source, need a positive and a negative
- RED: `5 failed, 7 passed` (five hygiene tests added together: a mild departure from strict one-test-per-cycle, noted honestly). GREEN: structure checks; `12 passed`.

## Slice 6: honesty about verification, bad regex is a reported problem not a crash, Rule Version history is exercised
- RED: `4 failed, 13 passed`. GREEN: verification honesty rule, regex compile checks, per-version expectations; `17 passed`.

## Slice 7: non-email Items (feed entry, JSON record) go through the same tester
- RED: `4 failed, 17 passed` (feed and JSON samples unsupported). GREEN: feed/JSON parsers + sample dispatcher; `21 passed`.

## Slice 8: absence trigger: an anchor Event with no follow-up inside the window fires exactly once (seam 4)
- RED: collection error (`triggerkit.absence` did not exist). GREEN: `evaluate_absence` + ISO duration parser; `5 passed`.

## Slice 9: absence triggers are testable through the sample tester with timeline Samples
- RED: `1 failed, 5 passed`. GREEN: tester dispatches absence samples to `evaluate_absence`; `27 passed`.

## Slices 10-15: runtime (seam 2). Each test below was added and run red before its code; summary of reds.
- Slice 10-15 (runtime): the 8 runtime tests were written together (a horizontal-slicing lapse; I flag it rather than hide it). RED: collection error, `triggerkit.runtime` missing. GREEN: `Runtime`, `EmlFolderSource`; `8 passed`.
- Finding from test 8 (two Triggers match one message): the Dedupe Key must include the Trigger, i.e. (trigger, source, id). ADR 0003 and GLOSSARY amended.

## Slices 16-19: health lifecycle (lifted from the prototype), drift detection, adaptive polling (seam 3)
- RED: 2 collection errors (modules missing). GREEN: `health.reduce` (ported from the prototype; tests mirror its walkthroughs), `health.detect_drift`, `schedule.next_delay`, `tools/drift_check`; `56 passed`. (Tests for health, drift and schedule were again written together before the code.)

## Slice 20: the tester's command line: exit code and per-trigger lines
- RED: 2 failed (no `main`). GREEN: command-line wrapper with PASS/FAIL lines and exit code; `58 passed`.

## Slice 21: seed collection runs green through the real tester
- First run over the 8 seed Triggers: 7/8 pass; the privacy lint rejected the Nexus-style Trigger's invented `ttp.example.gov` sender (not a reserved domain). Fixed by moving the sample sender to the reserved `.example` TLD and widening that Trigger's Prefilter accordingly, rather than weakening the lint.

## Slice 22: the real collection and the runtime agree (integration through both seams)
- RED: 2 failed (runtime CLI missing; folder source was not recursive). GREEN: `rglob` in `EmlFolderSource`, `triggerkit.cli`; `62 passed`.

## Final verification (fresh `git clone` into /tmp, new venv)
- `python -m pytest` -> `62 passed`
- `python -m tools.sample_tester triggers` -> `8/8 triggers pass`
- Mutation check: each of the 8 seed Triggers was mutated so its rules match everything (absence: window shortened to 1s); the tester reported all 8 as failing, so the samples have teeth.

# Phase 2 (feed, list diff, content hash, heartbeat absence, combination)

## Slices 23-28: feed adapter (RSS and Atom, whole feeds, injected fetch; no network in tests)
- RED: collection error (`FeedSource` missing). GREEN: `parse_feed` (RSS, Atom, single entry; DOCTYPE refused), `FeedSource` with injected fetch, `FeedFileSource`, `SourceError`; `69 passed` (7 new).

## Slices 29-40: list-page id diff and content hash adapters (snapshot sources)
- RED: collection error (`triggerkit.snapshot_sources` missing). GREEN: `ListDiffSource` (baseline first run, capped seen-id cursor, zero-rows guard), `ContentHashSource` (region, script/style/tag stripping, ignore regexes, whitespace collapse, sha256, optional number with delta and delta %, flip-back-unique ids, region guard); `89 passed` (20 new).
- Decision: a page that stops matching `item_regex`/`region_regex` is a SourceError that commits nothing. A layout change must show up as drift/health, never as "all listings removed" or "content changed".

## Slices 41-: heartbeat absence and combination (derived triggers)
- RED: import error (`triggerkit.combine`). GREEN: heartbeat mode in `evaluate_absence` (reference = latest expected event else `since`; one id per lapse, so a lapse fires once and a new lapse fires again), `evaluate_combination` (`a_and_b` with `order`, `a_and_not_b`, `where`, split/shared correlation keys, earliest-B pairing, stable ids); `105 passed` (16 new).
- RED: `Runtime.run_derived` missing. GREEN: derived evaluation over other triggers' stored Events, INSERT OR IGNORE with deterministic ids, outbox, heartbeat start recorded as the cursor, self-events excluded, non-derived triggers rejected; `112 passed` (7 new). Found while writing it: derived triggers only see fields an upstream trigger lists in `event.fields`, so upstream triggers must export every correlation key.
- RED: 11 failures in `tests/test_sample_tester_phase2.py` (the tester only knew single-item samples and absence timelines). GREEN: `triggerkit/samples.py` (`sample_items`: multi-entry feeds, `.snap` snapshots through the real adapters), tester dispatch for combination/heartbeat timelines, observe regex and `id_group` checks, schema blocks (`list_diff`, `content_hash`, absence modes, `combination`, `web` source); `127 passed` (15 new). `fields` expectations now match extracted fields or Item fields.
- Collection: 10 new triggers authored (see `triggers/`); the tester caught every deliberate mutation (changed title rule, wider window, moderate severity let through, broken ignore regex). `tests/test_collection.py` now asserts 18 triggers and runs four of them end to end (payment chain over `billing-payment-failed` samples, flight chain with a calendar Event, job list diff via real YAML, advisory feed file). CLI: `run` supports feed/list_diff/content_hash over local files, new `derive`; `140 passed`.
- Real-world finding while writing the advisory trigger: the live feed URL is https://github.com/security-advisories.atom (an `advisories.atom` guess returned HTTP 406), entries have no `<link>`, categories use a `term` attribute, and ~78% of entries are malware-package advisories, so the trigger excludes them. Two parser bugs fixed from that (Atom `term`, publication-time priority), each with a test first.

# Phase 3 (live HTTP, Gmail, scheduler, live verification)

## Slices 41-: polite HTTP fetcher (mocked transport; real transport tested against a loopback server)
- RED: collection error (`triggerkit.http` missing). GREEN: `PoliteFetcher` + `HttpState` + `UrllibTransport`: User-Agent naming the project, robots.txt (TTL cache, Crawl-delay, 5xx defers), per-host spacing persisted in SQLite (short waits sleep, long raise `PoliteDeferral`), ETag/If-Modified-Since with cached body on 304, Retry-After (seconds or date; long ones block the host across calls), exponential backoff with jitter, timeout, size cap, http/https only; `21 passed`. The real transport is exercised against a loopback server (gzip, 304, redirect, timeout, size cap, 500, refused): `6 passed`.
- RED then GREEN: `JsonListSource` (json_item over a list or `array_path`, epoch and null times), `list_diff` `format: json`, `observe_url`/`live_source` wiring that passes a Trigger's `polite.min_interval` to the fetcher. Bug found by a test: summary templates with `{location.name}` crashed `str.format`; replaced by `render_summary` (dotted paths, unknown placeholders kept). `177 passed`.

## Slices 50-: Gmail adapter (read-only, historyId cursor), mbox, scheduler
- RED then GREEN, `tests/test_gmail.py` (fake Gmail REST API, synthetic JSON; no account, no network): credentials from env or a file refused when group/world readable or inside an un-ignored git work tree (decided by `git` itself); refresh-token flow with caching; tokens carrying anything beyond `gmail.readonly` refused; GET-only client with one retry on 401; `GmailSource` (first run lists by `after:` query with the historyId taken BEFORE listing; incremental via `history.list` messageAdded + INBOX label with paging; deleted messages skipped; duplicates collapsed; expired history (404) falls back to a query after the last seen time and re-baselines; paging and `max_messages` cap; missing Date uses Gmail `internalDate`); a parity test shows Gmail and the .eml folder yield identical events for the same messages; `MboxSource`; the loopback + PKCE `authorize` helper (state check, scope check, 0600 file). `23 passed`. Found in review: a stray empty `/tmp/.git` made a naive `.git` directory walk reject test files, so the check now asks `git rev-parse` instead.
- RED then GREEN, `tests/test_scheduler.py` and `tests/test_cli.py`: config loading (relative paths, duplicate ids, email triggers need a source), due times / adaptive and failure back-off persisted in SQLite, source triggers before derived ones, a polite deferral rescheduled exactly and not counted as a failure, SIGTERM stops the loop after the running instance (subprocess test). Bugs found by tests: `run_once` flattened exceptions to text so the scheduler could not see `PoliteDeferral` (fixed with `RunReport.exception`); the CLI required a location argument that `--loop` and `--live` do not have.
- RED then GREEN, `tests/test_sample_tester_phase2.py`: schema and tester accept `list_diff` `format: json` (needs `id_field`, not `item_regex`) and still require `item_regex` otherwise.

## Slices 60-: live verification (public sources; `tools/live_verify.py`, report in `docs/verification/2026-12-02.md`)
Not part of CI. Findings that changed the collection, all found by running against reality rather than by the synthetic samples:
- `cloud-status-incident-opened` rule v1 matched 0 of 25 real items on the GitHub status feed: the date stamp contains `<var>` tags (`<small>[^<]*</small>` never matched) and an open incident's newest status is usually a generic `Update`. Rule v2 added, v1 kept in `match_history`; two trimmed public items added as samples with `expect_by_version` (v1 no match, v2 match). A first v2 draft let `<small>.*?</small>` span several updates and matched a resolved incident; the public negative sample caught it.
- `www.githubstatus.com` answers about one request in three with an AWS WAF CAPTCHA page (HTTP 405). The fetcher reports it as a failure; the check retries on the next polite interval and does not try to defeat the challenge. Recorded in the trigger's `known_failures`.
- `job-posting-new` moved from an invented HTML layout to the Greenhouse job-board JSON API (new `list_diff` JSON mode) because a real, public, stable source exists; samples rewritten in that shape.
- Positive paths for the terms page and the job board could not be observed (no real change within minutes) and are recorded as simulated.

## Slices 70-: folder format (SPEC.md, ADR 0009)
- RED then GREEN, `tests/test_trigger_folder.py`: writing a compiled trigger as a folder and loading it back gives the same object; only name/description/source in the frontmatter by default; skill and verified status round-trip; the validator reports each defect (no TRIGGER.md, no frontmatter, each required field, name != folder, unknown key, missing body section, rules.yaml missing or schema-invalid or bad regex, unlisted/missing/misplaced samples, status without VERIFICATION.md or without live evidence, derived/source mismatch, prompt without skill); `tools.validate` passes the collection and fails a committed broken fixture.
- Migration of the 18 triggers by script; the compiled object of every trigger was compared with the old YAML (everything except the rewritten description and the evidence lines moved to VERIFICATION.md): 0 differences.
