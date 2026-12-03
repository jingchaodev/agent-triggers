---
name: tax-form-1099-ready
description: Fires on email from a financial institution saying a 1099 or other tax document is ready to download. Useful for US taxpayers collecting forms at tax time.
source: email
tags:
- finance
- taxes
- email
---

# Tax form 1099 ready

## What it observes

Fires on mail from a financial institution saying a 1099 tax form or tax document is ready to download. Tax guides, deadline reminders and ordinary statements do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_addr` matches the pattern `(?i)^(tax|taxes|tax-?documents?|documents?|statements?|no-?reply|support|notifications?)@`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(\b1099(-[A-Z]{1,5})?\b.*\b(ready|available)\b|\b(ready|available)\b.*\b1099\b|tax (form|document|statement)s?.{0,40}\b(ready|available)\b)`
  - NOT:
    - `subject` matches the pattern `(?i)(webinar|guide|tips|how to|sale|software|deadline|reminder)`

Fields extracted for the Event: `form`, `tax_year`, `institution`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- educational mail about reading a 1099 (near miss) (`samples/negative/1099-guide.eml`)
- ordinary statement that is ready (`samples/negative/monthly-statement.eml`)
- deadline reminder (`samples/negative/tax-deadline-reminder.eml`)

## Known failures

- Only the US 1099 family is recognised; other jurisdictions' forms (T4, P60, ...) are not covered.
- Institutions that deliver tax forms only inside the app are not covered.
- tax_year is read from a 'Tax year: YYYY' line; other layouts leave it blank.
