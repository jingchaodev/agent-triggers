---
name: trusted-traveler-status-update
description: Fires on government email reporting a change in a trusted-traveler (NEXUS-style) application. Illustrative example of versioned rules; useful as a template for applicants waiting on a status change, after adapting it to the real sender.
source: email
tags:
- travel
- government
- email
- self-healing-example
---

# Trusted-traveler (NEXUS-style) application status update

## What it observes

Illustrative self-healing example. Fires on a government sender's mail that reports a change in a trusted-traveler application. The subject format is deliberately versioned: the sender is assumed to have renamed it once. The Prefilter also accepts the reserved .example TLD only so the synthetic Samples can run; a real deployment would narrow it to the observed sender domain. The wording and dates are INVENTED to demonstrate Rule Versions; the real sender format must be observed by the owner before this Trigger is trusted.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_domain` matches the pattern `(?i)\.(gov|gc\.ca|example)$`

Rule version 2 (in `rules.yaml`) fires when:

- `subject` matches the pattern `(?i)^(update on your|your) (nexus |trusted traveler )?(application|enrollment)`

Fields extracted for the Event: `status`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- program newsletter from the same agency (`samples/negative/newsletter.eml`)
- enrollment-centre survey (`samples/negative/survey.eml`)

## Known failures

- ALL sender domains, subjects, status words and dates here are invented; nothing was observed from a real agency.
- Agencies that send a bare portal-notification email with a generic subject cannot be caught by subject rules; they need a body-based rule.
