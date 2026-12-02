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
