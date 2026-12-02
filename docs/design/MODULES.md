# Module design

Produced with the `codebase-design` skill (deep modules, seams, "design it twice", deletion test). Vocabulary: module, interface, seam, adapter, depth, leverage, locality. Domain vocabulary: GLOSSARY.md.

The skill suggests spawning parallel sub-agents for "design it twice"; the three constrained designs were produced sequentially, each under a different constraint from the skill.

## Candidate: the Runtime (the module that turns a Source into Events)

Constraints any interface must satisfy: one Trigger + one Source + a Store in; Events out; Cursor/Event/outbox written atomically (ADR 0003); replay-safe; no real network in tests; works for email, feed and JSON Items alike.

### Design A: minimise the interface (1 entry point)
```python
run_once(trigger, source, store, now) -> RunReport
```
Everything (fetch, parse, prefilter, match, extract, dedupe, build Event, write, advance Cursor) is behind it. Inspection via `store.events(trigger_id)`.
- Leverage: very high; one function to learn. Locality: high.
- Weak: `store` is a concrete SQLite thing in the signature, hard to swap; `now` and `store` are required noise for a quick "does this Item match" check.

### Design B: maximise flexibility (pipeline of hooks)
`Pipeline(source, filters=[...], extractors=[...], deduper, sink, cursor_store).run()`, each stage a protocol.
- Flexible, but every stage is a seam with exactly one adapter today. "One adapter = hypothetical seam." Large interface, thin implementation: a shallow module. Rejected.

### Design C: optimise the common caller (CLI-shaped)
`triggerkit run triggers/email/x.yaml --source ./mailbox --db state.sqlite` and nothing importable.
- Trivial default case, but untestable at a seam without subprocesses, and a Consumer cannot embed it.

### Recommendation: A, with a pure core exposed beside it (hybrid A + C)
- `evaluate(trigger, item) -> Outcome` is pure and separate: Match Rules + extraction, no state. It is what the sample tester, the Backtest and the Runtime all call. Deletion test: delete it and the same logic reappears in three callers, so it earns its keep.
- `Runtime.run_once(trigger, source, now)` = Design A with the Store owned by the Runtime (`Runtime(store_path)`), so callers never touch SQLite.
- The CLI (Design C) is a thin wrapper over those two.
- The only external seam with variation is the **Source adapter**; two real adapters exist from day one (email-folder and feed/JSON item), so the seam is real, not hypothetical.

## Modules (interfaces in one line each)

| Module | Interface | Hides | Deep? |
|---|---|---|---|
| `spec` | `load_trigger(path) -> Trigger`, `validate(dict) -> [Problem]` | JSON Schema, semantic checks (regex compiles, sample files exist, method-specific blocks), ladder tier | Yes |
| `match` | `evaluate(trigger, item) -> Outcome` | rule tree, operators, extraction, version selection | Yes (pure) |
| `sources` (seam) | `Source.fetch(cursor) -> Batch`, `Source.parse_sample(path) -> Item` | MIME parsing, feed/JSON normalisation, ordering, cursor encoding | Yes; 2 adapters |
| `runtime` | `Runtime(path).run_once(trigger, source, now) -> RunReport`, `.events()`, `.outbox()`, `.cursor()` | SQLite schema, transaction, dedupe, outbox | Yes |
| `absence` | `evaluate_absence(trigger, events, now) -> [Event]` | window arithmetic, correlation, de-duplication of firings | Yes (pure) |
| `health` | `match_rate(...) -> RateReport`, `detect_drift(...)`, `reduce(state, signal) -> state` | thresholds, minimum-sample rule, lifecycle legality | Yes (pure; lifted from prototype) |
| `schedule` | `next_delay(trigger, empty_streak, rng) -> seconds` | backoff, jitter, clamps | Small but pure |
| `tools/sample_tester` | `test_path(path) -> [TriggerReport]` + CLI | everything above, plus Sample lint | Top-level seam |
| `tools/drift_check` | `check(trigger, recent_items) -> DriftReport` + stub `propose_repair` | window logic, baseline compare | Stub |

## Test seams (the `tdd` and `to-spec` skills require agreeing these first)

Test seams (recorded in OPEN_QUESTIONS.md Q10) were chosen as follows. One-line note on what each catches and misses.

1. **`sample_tester.test_path`**: highest seam. Catches schema errors, wrong predicates, parse errors, false alarms, sample-privacy violations across the real collection. Misses stateful behaviour (cursor, dedupe).
2. **`Runtime.run_once` + `Runtime.events()`**: catches dedupe, cursor, atomicity, replay. Misses real-source quirks.
3. **`health` / `detect_drift` / `schedule` pure functions**: catches thresholds and lifecycle rules. Misses wiring into a scheduler.
4. **`absence.evaluate_absence`**: catches window and correlation edge cases.

No test touches `spec`, `match` or the SQLite schema directly except through these seams.
