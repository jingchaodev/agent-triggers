# PRD: Open trigger collection

Produced with the `to-spec` skill (synthesis of the design discussion, no interview). Vocabulary from GLOSSARY.md; decisions from docs/adr/. The format reference lives in spec/README.md.

## Problem Statement

A proactive agent needs to be woken by things that happen in the world: a recruiter replies, a payment fails, a parcel is delayed, a cloud provider reports an incident, an expected shipment never arrives. Most of these Sources offer no event API, or offer one only to platforms. Today every agent author re-invents, privately and untested, the same fragile glue: "poll Gmail, check the subject looks like X". When the sender changes a subject line the glue silently stops working and nobody notices. There is no shared, reviewable, tested place where such recipes accumulate.

## Solution

A public collection of declarative Triggers, one folder each (SPEC.md, ADR 0009), grouped by Source, each shipped with Positive and Negative Samples and Verification metadata, plus a JSON Schema, a sample tester that runs in CI, a drift checker, and a thin reference runtime that proves the format by running an email Trigger end to end over local files. Any agent runtime can adopt Triggers and bind them to its own skills. The format has a built-in model of Drift, Rule Versions and Repair so Triggers can be kept alive by a human or by an LLM under Backtest.

## User Stories

1. As an agent author, I want a catalog of ready Triggers grouped by Source, so that I do not write email-parsing glue from scratch.
2. As an agent author, I want every Trigger to emit the same Event envelope, so that my Consumer handles all Sources the same way.
3. As an agent author, I want Events to have a stable id and a Dedupe Key, so that re-reading a mailbox never wakes my agent twice.
4. As an agent author, I want a Trigger to name the skill or prompt to run, so that "when" and "how" stay separate and I can swap the skill.
5. As an agent author, I want a plain "notify" Action as the default, so that I can start without writing a skill.
6. As an agent author, I want a Trigger's Reliability Tier visible, so that I know whether I am relying on a native event or a scraped hash.
7. As an agent author, I want Triggers expressed as data, so that I can review a contribution in a minute and not audit code.
8. As an agent author, I want the runtime to be optional, so that I can adopt the Triggers inside my own scheduler.
9. As a user, I want to be told when a Trigger has stopped matching, so that I do not discover a month later that I missed an interview invite.
10. As a user, I want a repaired Trigger to be rolled back automatically if it misbehaves, so that an LLM mistake cannot spam me.
11. As a user, I want a quiet inbox not to be reported as breakage, so that I am not pestered by false health alarms.
12. As a user, I want my private emails never to appear in the public repo, so that contributing is safe.
13. As a user, I want to see why a Trigger fired (which fields matched, which Rule Version), so that I can trust and tune it.
14. As a user, I want a cap on interruptions per Trigger, so that a noisy Trigger cannot take over my attention.
15. As a contributor, I want a template and a one-command tester, so that I know my Trigger is correct before opening a pull request.
16. As a contributor, I want the tester to tell me which Negative Sample my rules wrongly matched, so that I can tighten them.
17. As a contributor, I want the tester to fail on a Sample with a real-looking email address, so that I never leak by accident.
18. As a contributor, I want to record Verification (date, verifier, evidence, known failures), so that readers know how fresh the recipe is.
19. As a contributor, I want a Trigger marked stale when its Verification is old, so that readers are not misled by a dead recipe.
20. As a contributor, I want to add a new Rule Version while keeping the old one, so that a format change is a documented event, not an overwrite.
21. As a maintainer, I want CI to run every Trigger's Samples on every pull request, so that a bad rule cannot merge.
22. As a maintainer, I want naming and layout conventions enforced mechanically, so that review time goes to substance.
23. As a maintainer, I want Triggers to declare a polite polling interval, so that the collection does not teach agents to hammer sites.
24. As a runtime author, I want a Source adapter interface with fetch-from-Cursor and parse-sample, so that I can implement my own adapter for Gmail or IMAP.
25. As a runtime author, I want the reference runtime to write Events, outbox and Cursor in one transaction, so that I have a correct example to copy.
26. As a runtime author, I want adaptive polling (backoff, jitter) described in the Trigger, so that cost drops when nothing happens.
27. As a runtime author, I want cheap Prefilter rules to run before any LLM gate, so that cost stays proportional to relevant mail.
28. As an evaluator, I want per-Trigger Miss, False Alarm, Interruption and cost metrics defined, so that Triggers can be compared and improved.
29. As an agent author, I want Absence Triggers ("expected X did not follow Y in N days"), so that silence can wake my agent.
30. As an agent author, I want Combination Triggers over other Triggers' Events, so that composite situations can be expressed without a new Source.
31. As a Drift handler, I want Match Rate versus baseline over a minimum-size window, so that drift is judged on evidence.
32. As a Drift handler, I want a Repair proposal to be Backtested against all Samples and recent unmatched Items, so that it cannot be applied if it matches a Negative Sample.
33. As a Drift handler, I want the previous Rule Version retained through a probation period, so that rollback is one step.
34. As a security reviewer, I want Triggers to contain no executable code and no secrets, so that the collection is safe to run.
35. As a security reviewer, I want email Triggers to only read, never to send or click, so that an Action cannot be hijacked by hostile mail content.
36. As a Consumer author, I want a mapping from Trigger Actions to other agent specs (Common Agents `Trigger`, Agentic Loops `event`, AIP-15 `triggers`), so that adoption is cheap.
37. As a newcomer, I want a README that explains the idea in a few paragraphs, so that I understand it in two minutes.
38. As an LLM generating a Trigger from a natural-language request, I want a strict schema and a tester to iterate against, so that I can self-correct before a human sees the result.

## Implementation Decisions

- Triggers are declarative YAML validated by JSON Schema; no executable code (ADR 0001).
- One Observation Method per Trigger; the Fallback Ladder is a ranking, alternatives are sibling Triggers (ADR 0005).
- Match Rules are a small all/any/not tree over field operators; extraction is by named regex captures from Item fields (ADR 0008).
- Event envelope fixed; Dedupe Key (source, id); at-least-once; Events, outbox rows and Cursor commit atomically (ADR 0003).
- Samples are mandatory, positive and negative, never private data (ADR 0002). Each Sample lists its Provenance and expected outcome in the Trigger file, and the tester also rejects Sample files that are not listed.
- Rule Versions: the current Match Rules are top-level; retired versions are retained in the file with reason and date. A Sample may state its expected outcome under a given older version, which documents the drift and powers Backtest.
- Absence Triggers and Combination Triggers observe Events, not Sources, and carry a correlation field and a window.
- Health is runtime state and never stored in the Trigger file; Verification is a human claim stored in the file.
- Drift is detected from Match Rate over a minimum-size window, never from errors (ADR 0006). A Repair is a proposal; only a Backtest-passing candidate may become active, with previous version retained under probation.
- Reference runtime: Python + SQLite, reads a folder of `.eml` files to run an email Trigger end to end; no real mail access (ADR 0007).
- Polling policy is in the spec: interval, jitter, backoff cap, and a `polite` block for web Sources.
- The LLM gate (classify) is a spec field for Consumers; the reference runtime does not execute it.

## Testing Decisions

- A good test exercises behaviour through one of four agreed seams and survives refactors: the sample tester over a Trigger path, the Runtime's `run_once` with its inspection methods, the pure health/drift/schedule functions, and the Absence evaluation.
- Expected values are literals from the spec or hand-written Samples, never recomputed with the implementation's own logic.
- Each behaviour is built red then green in vertical slices.
- Prior art: Sigma's validator-in-CI pattern; Zapier's sample-versus-declared-output checks.
- The whole collection must pass the sample tester in CI; that is the integration test.

## Out of Scope

- Hosting a service, a UI, or accounts.
- Real Gmail/IMAP/Slack access, OAuth, secrets handling (adapters live in Consumers).
- Executing the LLM classify gate and the LLM Repair generator in the reference runtime (stubs and contracts only in phase 1).
- Event updates and edits to a previously emitted Event (e.g. a release edited later).
- Cross-Trigger deduplication of the same real-world fact seen by two Triggers.
- Browser-based Observation (specified in the ladder, not implemented).

## Further Notes

- Naming: published as `agent-triggers`. Remaining product questions are in OPEN_QUESTIONS.md.
- All sample Triggers in this draft use synthetic Samples modelled on the public shape of each Source; none has been Verified against a live Source, and each says so in its Verification block.
