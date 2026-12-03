---
name: application-no-response
description: Fires when a job application you submitted has had no reply from that company for 14 days. Useful for job seekers who want a nudge to follow up or move on.
source: derived
tags:
- jobs
- absence
- derived
---

# Job application with no response after 14 days

## What it observes

Absence trigger. Fires when a job.application_submitted Event has no job.response_received Event for the same company within 14 days. It observes other Triggers' Events, not a Source. Fires once per application.

Events emitted by other triggers. It fires when an expected Event does not arrive in time.

## How it decides

After a `job.application_submitted` Event, it waits P14D for a `job.response_received` Event with the same `company`. If none arrives in time, it fires once for that anchor.

## False positives

Near misses it must stay silent on (each is a negative sample):

- company replied (`samples/negative/reply-on-day-5.json`)
- only 10 days elapsed (`samples/negative/inside-window.json`)

## Known failures

- No trigger in this collection emits job.application_submitted or job.response_received; a Consumer must supply them (for example from its own sent-mail and inbox Triggers).
- Correlation is by an exact company string; spelling differences between sent and received mail defeat it.
- A reply that arrives after the Event fired does not retract it.
