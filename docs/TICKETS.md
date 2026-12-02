# Tickets

Produced with the `to-tickets` skill: tracer-bullet vertical slices, each with its blocking edges. Ticket granularity and blocking edges are recorded in OPEN_QUESTIONS.md (Q11). Tickets live as local files in docs/tickets/.

Status: `done-in-draft` = implemented in this draft; `in-progress`; `ready-for-agent` = can be picked up once blockers are done. The frontier is every ticket whose blockers are all done.


## Phase 1: fixed-rule email triggers

- **T-01 Trigger format tracer: one Trigger validates end to end** [done-in-draft] Blocked by: None (can start immediately). A contributor can write one Trigger file and run one command that says whether the file is valid and whether its Samples behave as declared.
- **T-02 Email Items: parse messages and match with Positive/Negative Samples** [done-in-draft] Blocked by: T-01. An email Trigger fires on its Positive Samples and stays silent on its Negative Samples, with extracted fields reported.
- **T-03 Runtime: run an email Trigger over a local folder, dedupe, emit Events, advance Cursor** [done-in-draft] Blocked by: T-02. Running the reference runtime twice over the same folder emits each Event once; adding one new message emits exactly one new Event; a failing fetch changes nothing.
- **T-04 Sample privacy lint and CI workflow** [done-in-draft] Blocked by: T-01. A pull request containing a real-looking email address in a Sample fails automatically in CI.
- **T-05 Seed collection of eight Triggers across Sources** [done-in-draft] Blocked by: T-02. Eight Triggers (status feed, GitHub release, recruiter, billing, parcel, flight, Nexus-style, absence) each with Positive and Negative Samples and honest Verification blocks.
- **T-06 Gmail read-only adapter behind the Source seam** [done-in-draft: tested against a fake of the Gmail REST API only; never run against a real mailbox] Blocked by: T-03. The same email Triggers run against a real Gmail mailbox using read-only access, with history-id Cursor, with no change to Triggers.
- **T-07 Outbox delivery: notify, command and wake-agent sinks** [ready-for-agent] Blocked by: T-03. Pending outbox rows are delivered to a chosen sink with retries, and a delivered row is never delivered twice by the reference runtime.

## Phase 2: health checks

- **T-08 Match Rate and Drift detection over a window** [done-in-draft] Blocked by: T-02. Given recent Items, the drift checker says whether a Trigger's Match Rate fell below its baseline, and refuses to judge on too few Items.
- **T-09 Health lifecycle state machine** [done-in-draft] Blocked by: T-08. Health moves only through legal transitions (healthy, suspect, repairing, candidate, probation, broken) as validated in the prototype.
- **T-10 Runtime tracks per-window stats and applies adaptive polling** [in-progress: per-run stats and the scheduler's adaptive polling exist; drift is not yet called after each run] Blocked by: T-03, T-08. The runtime records per-run Prefilter-pass and match counts, calls the drift check after each run, and uses backoff with jitter between polls.
- **T-11 Tell the user: drift, silence and broken notices** [ready-for-agent] Blocked by: T-07, T-10. When a Trigger goes suspect or broken, the user gets one concise notice, not one per run.

## Phase 3: self-healing

- **T-12 Repair contract: recorded proposals from recent unmatched Items** [ready-for-agent] Blocked by: T-09. Given recent unmatched Items and the Samples, a Repair step returns a candidate Rule Version; tests use recorded proposals, not a live model.
- **T-13 Backtest runner for candidate Rule Versions** [ready-for-agent] Blocked by: T-12, T-02. A candidate is rejected if it misses any Positive Sample or matches any Negative Sample, and its diff against recent unmatched Items is shown.
- **T-14 Swap, probation and rollback** [ready-for-agent] Blocked by: T-13, T-10. An accepted candidate becomes current with the previous version retained; a regression during probation restores it and notifies the user.

## Phase 4: natural-language generation and contributor tooling

- **T-15 Natural-language to Trigger draft with a tester loop** [ready-for-agent] Blocked by: T-13. A user describes what they want to be woken for; the generator proposes a Trigger plus synthetic Samples, iterates against the tester, and shows a backtest before enabling.
- **T-16 Contributor tooling: new-trigger scaffold and Sample sanitiser** [ready-for-agent] Blocked by: T-04. A contributor turns a real email into a sanitised Sample with one command and gets a reviewable diff, with leakage warnings.
- **T-17 Mapping docs to Common Agents, Agentic Loops and AIP-15** [ready-for-agent] Blocked by: T-01. A Consumer author can see how a Trigger's Action maps onto each ecosystem's trigger declaration.

## Phase 5: more sources, absence and combination

- **T-18 Feed adapter with polite live fetching** [done-in-draft: verified live on 2026-12-02, see docs/verification/2026-12-02.md] Blocked by: T-03. RSS/Atom Triggers run against a live URL honouring conditional requests and the polite interval.
- **T-19 GitHub release and issue adapters** [ready-for-agent] Blocked by: T-03. GitHub Triggers run against the public API with conditional requests and no auth by default.
- **T-20 Absence Triggers inside the runtime** [done-in-draft] Blocked by: T-03. The runtime evaluates Absence Triggers over the Event store on a schedule and emits one Event per overdue anchor, once.
- **T-21 Combination Triggers** [done-in-draft] Blocked by: T-20. A Trigger can fire when specified other Triggers' Events line up within a window.
- **T-22 List-diff and content-hash observation methods** [done-in-draft] Blocked by: T-18. Pages with no feed can be observed by id-diff of a list or a hash of a selected region, with ignore rules for noise. Done in draft over injected page text; live fetching is T-18.
- **T-24 Ten more draft Triggers: absence, combination, email, feed, list diff, content hash** [done-in-draft] Blocked by: T-18, T-20, T-21, T-22. application-no-response, backup-success-missing, payment-failed-not-recovered, flight-change-calendar-conflict, new-device-login, free-trial-ending, tax-form-1099-ready, github-advisory-critical-published, job-posting-new, terms-of-service-changed, each with positive and near-miss negative Samples.
- **T-25 N-way combination: all-of / any-of over several Event types, and hour-level overlap** [ready-for-agent] Blocked by: T-21. A Trigger can require three or more Events, or any one of several, and flight-change-calendar-conflict can compare times, not only dates.
- **T-23 Evaluation harness: Miss, False Alarm, Interruption, cost** [ready-for-agent] Blocked by: T-10. Per-Trigger metrics computed from labelled history so Triggers can be compared and regressions caught.

## Suggested order of work (frontier now)

Done in draft: T-01 to T-05, T-08, T-09, T-20 (anchor and heartbeat absence in `Runtime.run_derived`), T-21 (pairwise `a_and_b` / `a_and_not_b`), T-22 (list diff and content hash over injected page text), T-24. Partly done: T-10 (per-run stats table and the pure next_delay exist; not wired to a scheduler) and T-18 (RSS/Atom parsing, cursor and baseline done over an injected fetch; no live HTTP, conditional requests or polite-interval enforcement). Next frontier: T-06, T-07, T-10, T-12, T-16, T-17, T-18 (live fetch), T-19, T-25.
