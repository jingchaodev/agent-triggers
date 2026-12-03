---
name: flight-schedule-change
description: Fires on airline email about a schedule change, delay, cancellation, rebooking or gate change. Useful for travellers and the assistants who manage their trips; check-in reminders and sales stay silent.
source: email
tags:
- travel
- flights
- email
---

# Flight schedule change or cancellation

## What it observes

Fires on airline mail about a schedule change, delay, cancellation, rebooking or gate change. Check-in reminders, sales and loyalty mail do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_domain` matches the pattern `(?i)(^|\.)(united\.com|delta\.com|aa\.com|alaskaair\.com|southwest\.com|jetblue\.com)$`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(schedule change|flight (change|update)|change to your (flight|itinerary|trip)|your flight (has been )?(delayed|cancel+ed|rebooked)|gate change)`
  - NOT:
    - `subject` matches the pattern `(?i)(check[- ]in|sale|deals?|miles|mileage|rewards|survey)`

Fields extracted for the Event: `flight`, `locator`, `departure_date`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- check-in reminder mentions the flight (near miss) (`samples/negative/check-in-reminder.eml`)
- marketing (`samples/negative/fare-sale.eml`)

## Known failures

- Airlines that notify via app push or SMS only are not covered.
- departure_date is only extracted from a "Departure date: YYYY-MM-DD" line; mail with another layout still fires but carries no date, so it cannot feed flight-change-calendar-conflict.
- Codeshare mail sent from a partner airline domain is not in the Prefilter.
