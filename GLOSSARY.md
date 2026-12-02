# Trigger Collection

An open collection of declarative, sample-backed recipes ("triggers") that turn things happening in sources that offer no event API into events a proactive agent can be woken by.

## Language

### The recipe

**Trigger**:
A declarative recipe that says how to observe a source, which observations count, and what event to emit. A Trigger is a file in this collection; it is not running anywhere.
_Avoid_: rule, watch, alert, automation, monitor

**Source**:
An external system a Trigger observes (a mailbox, a status page, a GitHub repo, a carrier's emails).
_Avoid_: integration, provider, connector

**Observation Method**:
The way a Trigger gets at its Source: native event, email message, feed item, list diff, content hash, browser, or inference over other events.
_Avoid_: collector, scraper, fetcher

**Fallback Ladder**:
The fixed preference order of Observation Methods, most reliable first: native event, email, feed, list diff, content hash, browser.
_Avoid_: priority list, strategy chain

**Reliability Tier**:
The rank of a Trigger's Observation Method on the Fallback Ladder.
_Avoid_: quality, confidence

**Absence Trigger**:
A Trigger that fires when an expected Event has not followed an anchor Event within a time window, or (heartbeat) has not been seen for an interval.
_Avoid_: timeout alert, missing-event rule

**Combination Trigger**:
A Trigger that fires when two other Triggers' Events line up under a condition: an A and a B within a window, or an A and no B. N-way conditions are not yet defined.
_Avoid_: composite, compound

### What flows

**Item**:
One thing seen at a Source in a single Observation, normalised into named fields (one email, one feed entry, one JSON record).
_Avoid_: message, record, row, payload

**Match Rules**:
The cheap, deterministic conditions an Item must satisfy for the Trigger to fire, including any field extraction.
_Avoid_: filter, parser, regex, predicate (in prose)

**Prefilter**:
The part of the Match Rules that is cheap enough to run on every Item before anything else.
_Avoid_: pre-check, gate

**Event**:
The unified envelope a Trigger emits: source, account, type, id, time, fields, raw_ref.
_Avoid_: notification, webhook, signal, message

**Dedupe Key**:
The triple (trigger, source, id) that makes an Event the same Event no matter how often the Source shows it. Two different Triggers matching one message are two Events.
_Avoid_: idempotency key, hash

**Cursor**:
The remembered position of a Trigger Instance in its Source, so the next Observation sees only new Items.
_Avoid_: checkpoint, offset, watermark

**Action**:
The binding from an Event to what a consumer should do: notify, or run a named skill with a prompt.
_Avoid_: handler, callback, workflow

**Consumer**:
The agent runtime that receives Events and runs Actions.
_Avoid_: subscriber, client, agent (when meaning the runtime)

### Running it

**Trigger Instance**:
A Trigger bound to one account at a Source, with its own Cursor and health.
_Avoid_: subscription, job, deployment

**Health**:
Whether a Trigger Instance is still seeing what its Trigger expects: healthy, suspect, repairing, candidate, active-on-probation, or broken.
_Avoid_: status (reserved for Verification), uptime

### Trust

**Sample**:
A stored Item with an expected outcome (match or no match), used to test a Trigger.
_Avoid_: fixture, example, test case

**Positive Sample / Negative Sample**:
A Sample the Trigger must fire on / must not fire on. A Negative Sample is a near-miss from the same Source, not a random item.
_Avoid_: good/bad sample, true/false case

**Provenance**:
Where a Sample came from: public, synthetic, or sanitised. Never raw private data.
_Avoid_: origin, source (taken)

**Verification**:
The recorded claim that a Trigger worked against the real Source at a date, by a named verifier, with its known failures.
_Avoid_: certification, approval

**Drift**:
The Source changing shape so that a Trigger's Match Rules silently stop matching what they used to.
_Avoid_: breakage, regression, outage

**Match Rate**:
The share of Items that pass a Trigger's Prefilter and also satisfy its Match Rules, over a window.
_Avoid_: hit rate, accuracy

**Rule Version**:
One numbered revision of a Trigger's Match Rules; earlier versions are kept for rollback.
_Avoid_: revision, patch

**Repair**:
A proposed new Rule Version generated from recent unmatched Items plus old Samples; it never takes effect until it passes Backtest.
_Avoid_: auto-fix, update, heal

**Backtest**:
Running a candidate Rule Version over all stored Samples and recent Items to see what it would have matched.
_Avoid_: dry run, replay

**Miss / False Alarm / Interruption**:
A real thing the Trigger did not fire on / a firing on something that was not real / a firing that actually reached a human.
_Avoid_: false negative / false positive / notification (taken)

## Relationships

- A **Trigger** observes exactly one **Source** by exactly one **Observation Method**.
- A **Trigger** has at least one **Positive Sample** and one **Negative Sample**.
- A **Trigger Instance** is one **Trigger** plus one account plus one **Cursor**.
- A **Trigger Instance** emits **Events**; each **Event** has one **Dedupe Key**.
- An **Event** is turned into work by an **Action**, run by a **Consumer**.
- A **Drift** is detected from a falling **Match Rate**, then answered by a **Repair**, vetted by a **Backtest**, recorded as a new **Rule Version**.
- An **Absence Trigger** and a **Combination Trigger** observe other **Events**, not a **Source**.

## Flagged ambiguities

- "Trigger" was used for the recipe, the running thing, and the firing. Resolved: **Trigger** is the recipe, **Trigger Instance** is the running thing, **Event** is the firing.
- "Notification" was used for the machine envelope and for informing a human. Resolved: the envelope is an **Event**; informing a human is just one kind of **Action**.
- "Skill" is not a term of this project: skills are the Consumer's "how"; a Trigger only names one in its **Action**.
