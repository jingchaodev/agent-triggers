---
name: terms-of-service-changed
description: Fires when the wording of a terms-of-service page changes (date stamps and page chrome ignored). Useful for people and legal or compliance teams who need to know when a service changes its terms.
source: web
status: verified
tags:
- legal
- web
- content-hash
---

# Terms of service text changed

## What it observes

Fires when the normalised text of a terms page changes. Date stamps, footers, scripts, markup and whitespace are ignored, so a re-published page with the same words does not fire. The first run only records the current text.

The normalised text of `{terms_url}`. A change of that text (after the ignore rules) is one Item.

## How it decides

Rule version 1 (in `rules.yaml`) fires when:

- `changed` equals `True`

## False positives

Near misses it must stay silent on (each is a negative sample):

- only the Last updated date moved (`samples/negative/date-stamp-only.snap`)
- footer year, script and extra markup changed outside the text (`samples/negative/footer-script-markup.snap`)
- reflowed whitespace (`samples/negative/whitespace-only.snap`)

## Known failures

- Only the changed flag and hashes are emitted; the Event does not say WHAT changed (no stored previous text).
- region_regex assumes the legal text lives in a <main> element; pages without one fail loudly.
- A page that varies per visitor (cookie banners inside main, A/B text) causes false changes.
- Pages rendered by JavaScript need the browser method, which is not implemented.
- The optional extracted-number threshold of content_hash is not used by this trigger.
