---
name: flight-change-calendar-conflict
description: Fires when an airline changes a flight on a date that already has a calendar event. Useful for travellers who need to rearrange plans when a schedule change lands on a busy day.
source: derived
tags:
- travel
- calendar
- combination
- derived
---

# Flight change on a day with a calendar event

## What it observes

Combination trigger (A and B). Fires when a travel.flight_changed Event and a calendar.event_scheduled Event share the same date. The window bounds how far apart the two Events may have been observed; the date correlation does the real work. Date-level only: it does not compare hours.

Events emitted by other triggers. It fires when two related Events occur together (or one without the other) within a window.

## How it decides

It fires on a `travel.flight_changed` Event and a `calendar.event_scheduled` Event within P90D, correlated on `departure_date = date`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- calendar event on another day (`samples/negative/different-date.json`)
- same date but observed more than 90 days apart (`samples/negative/observed-far-apart.json`)

## Known failures

- Upstream: the flight-schedule-change trigger emits departure_date only when the airline mail has a 'Departure date: YYYY-MM-DD' line; no trigger in this collection emits calendar.event_scheduled, so a Consumer must supply it (for example from a calendar webhook).
- Date-level only: a flight at 06:00 and a meeting at 22:00 on the same date still fire.
- Time zones are ignored: dates are compared as written.
