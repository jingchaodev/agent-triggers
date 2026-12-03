---
name: cloud-status-incident-opened
description: Fires when a Statuspage-style status page shows a new unresolved incident. Useful for engineers and on-call staff who depend on a cloud service and want to know about outages before users report them.
source: statuspage
status: verified
tags:
- status-page
- ops
- rss
---

# Cloud status page incident opened

## What it observes

Fires when an Atlassian-Statuspage-style RSS feed (history.rss) shows an incident whose latest update is Investigating, Identified, Monitoring or a generic Update, that is, an incident that is not resolved. It fires once per incident, the first time the incident is seen unresolved. Resolved incidents and scheduled maintenance do not fire.

Entries of an RSS or Atom feed at `https://{host}/history.rss`. Each entry is one Item (title, summary, link, guid, published time).

## How it decides

Rule version 2 (in `rules.yaml`) fires when:

- all of:
  - `summary` matches the pattern `(?s)^\s*<p>\s*(?:<small>(?:(?!</small>).)*</small>)?\s*(?:<br\s*/?>)?\s*<strong>(?:Investigating|Identified|Monitoring|Update)</strong>`
  - NOT:
    - `title` contains (any case) `maintenance`

Fields extracted for the Event: `status`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- same incident later: Resolved (`samples/negative/resolved.xml`)
- scheduled maintenance is not an incident (`samples/negative/maintenance.xml`)
- trimmed public item from the GitHub status feed (2026-12-02): newest update is Resolved (`samples/negative/live-resolved-incident.xml`)

## Known failures

- githubstatus.com answers roughly one request in three with an AWS WAF CAPTCHA page (HTTP 405, x-amzn-waf-action: captcha), observed 2026-12-02 with a plain User-Agent and with a browser one. The fetcher treats it as a failed fetch and the scheduler retries later; it does not try to defeat the challenge. Expect intermittent errors on this host, and other Statuspage pages behind the same WAF (several returned 405 at times).
- Statuspage pages with other wording or a custom status page (for example incident.io feeds, which use 'Status: Resolved') do not fit this rule.
- One incident re-appearing with a new status is the same guid, so only the first sighting fires (updates are out of scope). An incident first seen already resolved never fires.
- The synthetic samples are modelled on the real shape; the two public samples are trimmed copies of real items.
