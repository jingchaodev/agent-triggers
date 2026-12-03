---
name: billing-payment-failed
description: Fires on billing email saying a payment failed or a card was declined. Useful for anyone with subscriptions who wants to fix a payment before service is interrupted; receipts and promotions stay silent.
source: email
tags:
- billing
- finance
- email
---

# Subscription payment failed

## What it observes

Fires on billing mail saying a payment failed or a card was declined. Receipts, thank-you notes and upgrade promotions do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_addr` matches the pattern `^(billing|invoices?|payments?|accounts?|receipts?|no-?reply)@`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(payment (failed|declined|unsuccessful|problem)|(unable|failed) to (process|charge)|card (was |has been )?declined|past due)`
  - NOT:
    - `subject` matches the pattern `(?i)(receipt|thank you|thanks for your payment|upgrade|save \d+%)`

Fields extracted for the Event: `vendor`, `amount`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- successful payment receipt (`samples/negative/receipt.eml`)
- promotion that mentions payment plans (near miss) (`samples/negative/upgrade-promo.eml`)

## Known failures

- Prefilter by sender local part misses vendors that send from support@ or a person.
- Amount is the first dollar figure in the body; multi-line invoices may pick the wrong one.
- Non-English billing mail is not covered.
