---
name: payment-failed-not-recovered
description: Fires when a subscription payment failed and no successful payment from the same vendor followed within 3 days. Useful for anyone who wants to fix a card before a service is suspended, without being pinged for failures that already recovered.
source: derived
tags:
- billing
- combination
- derived
---

# Payment failed and not recovered within 3 days

## What it observes

Combination trigger (A and not B). Fires when a billing.payment_failed Event has no billing.payment_succeeded Event for the same vendor within 3 days. Fires once per failed payment.

Events emitted by other triggers. It fires when two related Events occur together (or one without the other) within a window.

## How it decides

It fires on a `billing.payment_failed` Event and NOT a `billing.payment_succeeded` Event within P3D, correlated on `vendor`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- payment succeeded for the same vendor (`samples/negative/recovered-on-day-2.json`)
- only 2 days elapsed (`samples/negative/inside-window.json`)

## Known failures

- billing.payment_failed comes from the billing-payment-failed trigger; no trigger in this collection emits billing.payment_succeeded, so a Consumer must supply it.
- Correlation is by the vendor display name; the failure and the receipt may name the vendor differently.
- A success that arrives after the Event fired does not retract it.
