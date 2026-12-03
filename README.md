# agent-triggers

<https://github.com/jingchaodev/agent-triggers>

Proactive agents need to be woken by things that happen in the world: a recruiter writes, a payment fails, a parcel is delayed, a cloud provider reports an incident, an expected shipment never ships. Most of those sources have no event API, so every agent author hand-writes the same fragile glue ("poll Gmail, check the subject looks like X") and never tests it. When a sender changes its subject line, the glue silently stops matching and nobody notices.

This project is an open collection of **triggers**, packaged like Agent Skills: one folder per trigger with a `TRIGGER.md` (a `name`, a `description` of when it fires and who it is useful for, the `source`, then plain-language prose), a `rules.yaml` with the executable rule, positive and negative `samples/`, and a `VERIFICATION.md` when it has been checked against the real source. The format is one page: [SPEC.md](SPEC.md). A trigger is not code. It is an observation method (email, RSS/Atom feed, JSON list, list-page id diff, page content hash, or an absence or combination over other events), a versioned set of match rules, an action binding (notify, or run a named skill: skills are the "how", triggers are the "when"), and verification metadata. Every trigger ships with positive samples it must fire on and negative near-misses it must not, so a bad rule cannot merge and a format change becomes a recorded rule version instead of silent blindness.

The repo also holds JSON Schemas, a `validate` command, a sample tester, a drift checker, and a deliberately thin Python + SQLite reference runtime that runs triggers end to end over local input (a folder of `.eml` files, an `.mbox`, a saved feed or page), over the live web through a polite HTTP fetcher, or over your own Gmail through the read-only API: it parses, dedupes on (trigger, source, id), emits events and an outbox row, and advances a cursor in one transaction. A small scheduler polls every configured trigger on its own interval. Self-healing (regenerate a rule from unmatched mail, backtest it, swap it in, keep the old one for rollback) is specified and partly implemented (drift detection and the health state machine); the LLM repair step is a stub. Five triggers have been run against real public sources and are marked `verified` (see [docs/verification/2026-12-02.md](docs/verification/2026-12-02.md) for exactly what was observed and what was simulated); the email triggers stay `draft` because there is no public live source for a mailbox.

**Status: open-source draft v0.3.** The collection holds 18 triggers (email, GitHub, status feed, web page, and derived absence and combination triggers): 5 `verified` against live public sources, 13 `draft`. Live fetching, the scheduler, and a Gmail adapter exist; the Gmail adapter has only been tested against a fake of the Gmail REST API, never against a real mailbox. The LLM repair step, outbox delivery sinks, IMAP and a browser method are not implemented. Contributions are welcome. Settled design decisions and remaining questions are in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md).


## Use from your agent

This collection is runtime-agnostic. Any agent or scheduler can consume it without adopting the reference runtime:

1. List triggers by reading only the frontmatter of each `triggers/<source>/<name>/TRIGGER.md` (`name`, `description`, `source`, optional `action.skill` and `status`). Load `rules.yaml` only for the triggers you enable. The format is [SPEC.md](SPEC.md); `python -m tools.validate <folder>` checks a folder.
2. Observe the source with the declared `observe.method`, or with your own adapter that yields the same Item shape.
3. Evaluate the trigger's `match` rules (and optional `llm_gate`) against each Item, then emit the unified Event envelope `{source, account, type, id, time, fields, raw_ref}`.
4. Honour the action: run the skill named in `action.skill`, or notify a human when there is none. Actions in this collection are read-only: they must not send mail, click links, or modify the source.

The Python package under `runtime/triggerkit/` is a thin proof of the format and a starting point, not a required dependency. See [SPEC.md](SPEC.md) for the format, [spec/README.md](spec/README.md) for the `rules.yaml` reference, and [CONTRIBUTING.md](CONTRIBUTING.md) to add a trigger.

## Licence

Code, schema, and documentation are licensed under [Apache-2.0](LICENSE). Sample data under `triggers/**/samples/` is dedicated to the public domain under [CC0 1.0](LICENSE-SAMPLES).

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest                        # unit and integration tests
.venv/bin/python -m tools.validate triggers       # check every trigger folder against SPEC.md
.venv/bin/python -m tools.sample_tester triggers  # validate every trigger and run its samples
.venv/bin/python -m tools.drift_check triggers/email/recruiter-interview-invite \
    triggers/email/recruiter-interview-invite/samples --now 2026-12-02T12:00:00Z
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run triggers/email/billing-payment-failed \
    triggers/email/billing-payment-failed/samples --db /tmp/state.sqlite
# feeds and saved pages: pass a file; derived triggers read Events already in the database
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run triggers/github/github-advisory-critical-published \
    saved-feed.atom --db /tmp/state.sqlite --no-baseline
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli derive triggers/derived/backup-success-missing --db /tmp/state.sqlite
```

## Live web sources

`run --live` fetches the trigger's `observe.url_template` (fill `{placeholders}` with `--param key=value`; the shipped triggers default to the public instance they were verified on) and runs it once:

```bash
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run triggers/github/github-release-published \
    --live --param owner=cli --param repo=cli --db /tmp/state.sqlite
```

All web access goes through one polite fetcher (`runtime/triggerkit/http.py`): a User-Agent that names this project, `robots.txt` honoured (cached 24 h, `Crawl-delay` respected), a minimum interval per host kept across restarts, conditional requests (`ETag` / `If-Modified-Since`, so an unchanged page costs a `304`), timeouts, a size cap, retries with exponential backoff and jitter on 5xx / 429 / network errors, and `Retry-After` honoured. A site that says no (robots, a CAPTCHA page, a long `Retry-After`) is never worked around: the run fails or is deferred and the scheduler retries later. Tests never touch the network (a mocked transport and a loopback server).

## Scheduler

```yaml
# config.yaml  (relative paths resolve against this file)
db: state.sqlite
instances:
  - trigger: triggers/github/github-advisory-critical-published     # web triggers poll live
  - trigger: triggers/github/github-release-published
    id: release-cli
    params: {owner: cli, repo: cli}                                     # one trigger, several instances
  - trigger: triggers/email/billing-payment-failed                 # email triggers need a source
    source: {type: gmail, query: "category:updates", initial_after: P2D}
  - trigger: triggers/derived/backup-success-missing               # derived triggers run after the sources
```

```bash
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run --loop --config config.yaml            # until Ctrl-C / SIGTERM
PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli run --loop --config config.yaml --once     # one pass, exit 1 if any instance errored
```

Each instance is polled on its trigger's `schedule` (adaptive back-off after empty runs, exponential back-off after failures, jitter). Due times and back-offs live in the SQLite file, so a restart neither polls early nor forgets a back-off. SIGINT/SIGTERM finish the instance in progress and exit cleanly. Events land in the `events` and `outbox` tables; delivery sinks (T-07) are not implemented, so read the outbox yourself or poll it from your agent.

## Connect your own Gmail (read-only)

The Gmail adapter uses the official Gmail API with **your own** OAuth client and the `gmail.readonly` scope; nothing is sent to anyone but Google, and credentials never go in this repository (the adapter refuses a credentials file that is group/world readable or sits inside an un-ignored git work tree, and refuses any token whose scopes go beyond read-only). It has so far only been tested against a fake of the REST API, so expect to report bugs.

1. In the [Google Cloud console](https://console.cloud.google.com/), create a project and enable the **Gmail API**.
2. Configure the OAuth consent screen (user type *External*) and add your own Google account as a **test user**.
3. Create credentials, **OAuth client ID**, application type **Desktop app**, and download the JSON (`client_secret_....json`). Keep it outside this repository.
4. On a machine with a browser (the consent flow uses a `127.0.0.1` loopback redirect with PKCE):
   ```bash
   mkdir -p ~/.config/agent-triggers && chmod 700 ~/.config/agent-triggers
   PYTHONPATH=runtime .venv/bin/python -m triggerkit.cli gmail-auth \
       --client-secret ~/Downloads/client_secret_XXXX.json --out ~/.config/agent-triggers/gmail.json
   ```
   Open the printed URL, approve **read-only** access, and the file is written with mode 600.
5. Point the runtime at it: `export TRIGGERKIT_GMAIL_CREDENTIALS=~/.config/agent-triggers/gmail.json` (or set `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET` and `GMAIL_REFRESH_TOKEN`).
6. Add the email triggers you want to a config (see above) with `source: {type: gmail, query: ..., initial_after: P2D}` and start `run --loop --config config.yaml`. The first run lists the last two days matching the query; later runs use the Gmail history API (and fall back to a dated query if the history id has expired).

Things to know: an app left in the *Testing* publishing status gets refresh tokens that **expire after 7 days** (re-run step 4), `gmail.readonly` is a Google *restricted* scope so publishing the app for other people needs Google's verification (not needed for your own test user), and changing your Google password revokes Gmail-scope refresh tokens ([Google's OAuth docs](https://developers.google.com/identity/protocols/oauth2#expiration)). Prefer no cloud setup? Export mail to a folder of `.eml` files or an `.mbox` and use `source: {type: eml|mbox, path: ...}`; the events are identical.

## Map

| Path | What |
|---|---|
| `spec/` | JSON Schemas (frontmatter, rules, verification) and the `rules.yaml` reference (`spec/README.md`) |
| `SPEC.md` | the trigger format on one page |
| `triggers/<source>/<name>/` | the collection: `TRIGGER.md`, `rules.yaml`, `samples/`, `VERIFICATION.md` |
| `runtime/triggerkit/` | reference runtime and pure modules (match, sources, absence, combination, health, schedule) |
| `tools/` | `validate`, `sample_tester`, `drift_check`, `live_verify` (live checks on public sources; not run in CI) |
| `docs/verification/` | what each live check observed, and what was simulated |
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
