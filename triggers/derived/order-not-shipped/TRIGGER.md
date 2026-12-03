---
name: order-not-shipped
description: Fires when an online order was confirmed but no shipping notice followed within 3 days. Useful for shoppers who want to chase a stalled order before it is too late to cancel.
source: derived
tags:
- shopping
- absence
- derived
---

# Order confirmed but not shipped within 3 days

## What it observes

Absence trigger. Fires when an order.confirmed Event has no order.shipped Event for the same order_id after 3 days. It observes other Triggers' Events, not a Source. Fires once per overdue order.

Events emitted by other triggers. It fires when an expected Event does not arrive in time.

## How it decides

After a `order.confirmed` Event, it waits P3D for a `order.shipped` Event with the same `order_id`. If none arrives in time, it fires once for that anchor.

## False positives

Near misses it must stay silent on (each is a negative sample):

- follow-up arrived (`samples/negative/shipped-on-day-1.json`)
- only 2 days elapsed (`samples/negative/still-inside-window.json`)

## Known failures

- Depends on upstream Triggers emitting order.confirmed and order.shipped with the same order_id field; none is included in this draft collection.
- A shipped notice that arrives late but before evaluation cancels the absence; one that arrives after firing does not retract it.
