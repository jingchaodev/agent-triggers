---
name: parcel-delivery-exception
description: Fires on carrier or retailer email reporting a delivery delay, failed attempt, address problem or return to sender. Useful for anyone waiting on a parcel; ordinary shipped and delivered notices stay silent.
source: email
tags:
- shipping
- parcels
- email
---

# Parcel delivery exception or delay

## What it observes

Fires on carrier or retailer mail that reports a delay, failed delivery attempt, address problem or return to sender. Shipped, out-for-delivery and delivered notices do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_domain` matches the pattern `(?i)(^|\.)(ups\.com|fedex\.com|usps\.com|dhl\.com|amazon\.com)$`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(delivery exception|attempt(ed)? (failed|unsuccessful)|delayed|delay|could not be delivered|undeliverable|held at|returned to sender|address (problem|issue))`
  - NOT:
    - `subject` matches the pattern `(?i)^(delivered|out for delivery|shipped|your (package|order) (has )?(shipped|been delivered))`

Fields extracted for the Event: `tracking`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- delivered notice mentioning the word delivery (`samples/negative/delivered.eml`)
- shipment confirmation (`samples/negative/shipped.eml`)
- promotion from the same retailer domain (near miss) (`samples/negative/free-shipping-promo.eml`)

## Known failures

- Small carriers and marketplaces with their own domains are not in the Prefilter.
- Subject-only match: a delay mentioned only in the body is missed.
