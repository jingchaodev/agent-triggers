---
name: backup-success-missing
description: Fires when the daily 'backup succeeded' notice has not arrived for a day plus six hours. Useful for anyone who relies on a backup job that only reports success, so silence is the failure signal.
source: derived
tags:
- backup
- absence
- derived
- heartbeat
---

# Daily backup success mail missing

## What it observes

Heartbeat absence trigger. Fires when no backup.succeeded Event has been seen for one day plus a six hour grace period. Fires once per lapse and again after the next lapse. If no success was ever seen, counting starts when the trigger first runs.

Events emitted by other triggers. It fires when an expected Event does not arrive in time.

## How it decides

It expects a `backup.succeeded` Event every P1D (grace PT6H). When the newest one is older than that, it fires once for the missed period.

## False positives

Near misses it must stay silent on (each is a negative sample):

- 29 hours since success; inside every + grace (`samples/negative/inside-grace.json`)
- a success arrived this morning (`samples/negative/recent-success.json`)

## Known failures

- No trigger in this collection emits backup.succeeded; a Consumer must supply it from the backup tool's success mail or webhook.
- A backup tool that also mails failures as backup.succeeded-looking subjects would mask outages; match its success wording strictly.
- One event per lapse: a backup that stays down for a week alerts once, not daily.
