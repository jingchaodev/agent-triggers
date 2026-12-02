# Design decisions and open questions

This document records decisions already taken for the public collection, and the questions that remain for maintainers and contributors. Earlier drafts phrased these as a live design interview; the answers below are now the project's defaults unless a later ADR supersedes them.

## Decisions taken

1. **Standalone collection.** The spec, Triggers and Samples live in their own repository. Any agent runtime is a Consumer that binds Triggers to its own skills. This collection is not part of a particular agent codebase. (ADR 0004, accepted.)

2. **Public, open source.** The repository is public. Code, schema and documentation are licensed under Apache-2.0; sample data under `triggers/**/*.samples/` is dedicated to the public domain under CC0 1.0. (See `LICENSE` and `LICENSE-SAMPLES`.)

3. **Samples are never private data.** Only public, synthetic or (in a private, gitignored overlay that is never published) sanitised Items may be used as Samples. A Sample in this repository must not contain a real personal inbox message. The sample tester rejects email addresses outside reserved example domains unless the Trigger lists a public sender domain. (ADR 0002.)

4. **Actions are read-only.** A Trigger may notify a human or name a skill to run; it must not send mail, reply, click links or modify the Source. `action.read_only: true` is required. Write-capable behaviour is a Consumer decision outside this collection.

5. **Match Rules are a small JSON/YAML DSL**, an all/any/not tree over a fixed operator set, not CEL or Liquid. The language is checkable and regenerable. Revisit if more than about 10% of Triggers need an escape hatch. (ADR 0008.)

6. **First sighting only, in v1.** An edited or updated Item (a status-page incident moving from Investigating to Resolved, a release later marked pre-release) does not re-fire. The Dedupe Key is `(trigger, source, id)`. Event updates are a possible later `event_kind: update` feature.

7. **An optional `llm_gate` field** may name a classification prompt that a Consumer can run only after the deterministic rules pass. The reference runtime does not execute it and this repository does not call a live model.

8. **Test seams** (see `docs/design/MODULES.md`): the sample tester, `Runtime.run_once` with its inspectors, the pure health/drift/schedule functions, and absence evaluation.

9. **Ticket granularity** of the 23 tickets in `docs/TICKETS.md` is the working breakdown. T-06 and T-07 may be merged if a Gmail adapter and delivery are built together.

10. **Repair policy defaults** in a Trigger's `health` block: `confirm_windows: 2` low windows before a Repair starts, `max_attempts: 3`, and a probation period after a swap. A candidate Rule Version goes live only after a passing Backtest; a regression during probation rolls back. A swap and a rollback should notify the Consumer's user once.

11. **Verification honesty.** `status: verified` requires `live_observed` evidence plus `last_verified` and a `verifier`. The verifier is the person (or handle) who ran the Trigger against the real Source. Automated runs may only claim `draft`, even if they observed a public API's shape.

## Still open

These do not block the v0.1 draft. Proposed defaults are in italics; a later ADR can change them.

1. **Where Health notices go.** Health is runtime state, not stored in the Trigger file. *The Consumer chooses the channel and wording; this collection only defines the states and when they change.*

2. **Consume RSSHub routes as a Source?** RSSHub already turns many sites into feeds, under AGPL. *Later: a `feed_item` Trigger may point `url_template` at an RSSHub instance. No RSSHub code is copied.*

3. **Combination Triggers in v1 or later?** *Later (ticket T-21). Absence Triggers are in the draft because they are the clearest "no event at all" case.*

4. **Which Triggers to verify first against live Sources?** The eight shipped Triggers stay `draft` until a contributor records live evidence. Recruiter-interview and trusted-traveler Triggers are the most format-sensitive; a live trusted-traveler Trigger needs sanitised examples of the real sender's current subject lines before it can be marked verified.
