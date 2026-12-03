---
name: free-trial-ending
status: verified
source: email
tags:
- billing
- subscriptions
- email
---

<!-- Deliberately broken fixture: validate must reject it (no description, name != folder, verified without VERIFICATION.md, missing section). -->

# Free trial ending soon

## What it observes

Fires on mail saying a free trial is about to end or has expired, so a paid plan can be cancelled or confirmed in time. Welcome mail, trial-extension offers and upgrade promotions do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_addr` matches the pattern `(?i)^(billing|subscriptions?|accounts?|no-?reply|team|hello|support|notifications?)@`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(\btrial\b.{0,40}\b(end(s|ing)?|expir(e|es|ing|ed)|last day)\b|\b(end(s|ing)|expir(es|ing))\b.{0,40}\btrial\b|last day of your (free )?trial)`
  - NOT:
    - `subject` matches the pattern `(?i)(started|welcome|get started|extend|tips|how to|upgrade and save|survey)`

Fields extracted for the Event: `vendor`, `days_left`, `amount`.

## Other notes

Near misses it must stay silent on (each is a negative sample):

- welcome mail mentions when the trial ends (near miss) (`samples/negative/welcome-trial-started.eml`)
- trial-extension referral offer (`samples/negative/extend-trial-offer.eml`)

## Known failures

- Prefilter by sender local part misses vendors that send from a person.
- days_left is only extracted from the body phrase 'ends in N days'; other phrasings leave it blank.
- amount is the first dollar figure in the body and may be a promotional price.
