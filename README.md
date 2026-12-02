# agent-triggers

<https://github.com/jingchaodev/agent-triggers>

Proactive agents need to be woken by things that happen in the world: a recruiter writes, a payment fails, a parcel is delayed, a cloud provider reports an incident, an expected shipment never ships. Most of those sources have no event API, so every agent author hand-writes the same fragile glue ("poll Gmail, check the subject looks like X") and never tests it. When a sender changes its subject line, the glue silently stops matching and nobody notices.

This project is an open collection of **triggers**: small declarative YAML recipes that say how to observe a source, which observations count, and what event to emit. A trigger is not code. It is an observation method (email, RSS/Atom feed, JSON list, list-page id diff, page content hash, or an absence or combination over other events), a versioned set of match rules, an action binding (notify, or run a named skill: skills are the "how", triggers are the "when"), and verification metadata. Every trigger ships with positive samples it must fire on and negative near-misses it must not, so a bad rule cannot merge and a format change becomes a recorded rule version instead of silent blindness.

The repo also holds a JSON Schema, a sample tester, a drift checker, and a deliberately thin Python + SQLite reference runtime that runs triggers end to end over local input (a folder of `.eml` files, a saved feed, a saved page; no real mailbox or network access): it parses, dedupes on (trigger, source, id), emits events and an outbox row, and advances a cursor in one transaction. Self-healing (regenerate a rule from unmatched mail, backtest it, swap it in, keep the old one for rollback) is specified and partly implemented (drift detection and the health state machine); the LLM repair step is a stub. No trigger has yet been verified against a live source.

**Status: open-source draft v0.2.** The collection holds 18 triggers (email, GitHub, status feed, web page, and derived absence and combination triggers). Live HTTP fetching, a Gmail adapter, and the LLM repair step are not implemented. All sample triggers are `draft`; contributions are welcome. Settled design decisions and remaining questions are in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md).


## Use from your agent

This collection is runtime-agnostic. Any agent or scheduler can consume it without adopting the reference runtime:

1. Load a file under `triggers/<source>/<name>.yaml`, validated against [`spec/trigger.schema.json`](spec/trigger.schema.json).
2. Observe the source with the declared `observe.method`, or with your own adapter that yields the same Item shape.
3. Evaluate the trigger's `match` rules (and optional `llm_gate`) against each Item, then emit the unified Event envelope `{source, account, type, id, time, fields, raw_ref}`.
4. Honour the bound `action`: notify a human, or run a named skill in your agent. Actions in this collection are read-only: they must not send mail, click links, or modify the source.

The Python package under `runtime/triggerkit/` is a thin proof of the format and a starting point, not a required dependency. See [spec/README.md](spec/README.md) for the format and [CONTRIBUTING.md](CONTRIBUTING.md) to add a trigger.

## Licence

Code, schema, and documentation are licensed under [Apache-2.0](LICENSE). Sample data under `triggers/**/*.samples/` is dedicated to the public domain under [CC0 1.0](LICENSE-SAMPLES).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                        # unit and integration tests
.venv/bin/python -m tools.sample_tester triggers  # validate every trigger and run its samples
.venv/bin/python -m tools.drift_check triggers/email/recruiter-interview-invite.yaml \
    triggers/email/recruiter-interview-invite.samples --now 2026-12-02T12:00:00Z
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run triggers/email/billing-payment-failed.yaml \
    triggers/email/billing-payment-failed.samples --db /tmp/state.sqlite
# feeds and saved pages: pass a file; derived triggers read Events already in the database
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run triggers/github/github-advisory-critical-published.yaml \
    saved-feed.atom --db /tmp/state.sqlite --no-baseline
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli derive triggers/derived/backup-success-missing.yaml --db /tmp/state.sqlite
```

## Map

| Path | What |
|---|---|
| `spec/` | JSON Schema and the format reference (`spec/README.md`) |
| `triggers/<source>/` | the collection: `<id>.yaml` plus `<id>.samples/` |
| `runtime/triggerkit/` | reference runtime and pure modules (match, sources, absence, combination, health, schedule) |
| `tools/` | `sample_tester`, `drift_check` |
| `tests/` | pytest, written test-first |
| `GLOSSARY.md`, `docs/adr/` | domain language and decisions |
| `docs/PRIOR_ART.md` | what exists and how this differs |
| `docs/PRD.md`, `docs/TICKETS.md`, `docs/tickets/` | spec and phased tracer-bullet tickets |
| `docs/design/` | module design, domain scenarios, prototype findings |
| `docs/DESIGN_PROCESS.md` | which design skill produced which artifact |
| `CONTRIBUTING.md` | how to write, sanitise and verify a trigger |
| `LICENSE`, `LICENSE-SAMPLES` | Apache-2.0 for code and schema; CC0 for samples |
| `SECURITY.md`, `CODE_OF_CONDUCT.md` | how to report a vulnerability; community expectations |

Findings from a throwaway logic prototype of the self-healing lifecycle are in `docs/design/PROTOTYPE_FINDINGS.md`.
