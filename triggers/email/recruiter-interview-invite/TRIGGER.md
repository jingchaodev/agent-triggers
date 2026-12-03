---
name: recruiter-interview-invite
description: Fires on email from an applicant-tracking system asking to schedule or confirm an interview or call. Useful for job seekers who do not want to miss an interview request among job-alert noise.
source: email
action:
  skill: recruiter-triage
tags:
- recruiting
- career
- email
---

# Recruiter interview or scheduling email

## What it observes

Fires on mail sent through a common applicant-tracking system that asks to schedule or confirm an interview or call. Job-alert digests, application receipts and social-network job recommendations do not fire.

Email messages in a mailbox the user connects (read-only). Each message is one Item with sender, subject and body fields.

## How it decides

A cheap pre-filter runs first; an Item must pass it:

- `from_domain` matches the pattern `(?i)(^|\.)(greenhouse\.io|greenhouse-mail\.io|lever\.co|ashbyhq\.com|myworkday\.com|myworkdayjobs\.com)$`

Rule version 1 (in `rules.yaml`) fires when:

- all of:
  - `subject` matches the pattern `(?i)(interview|schedule|scheduling|availability|next steps|phone screen|on-?site|call with|chat with)`
  - NOT:
    - `subject` matches the pattern `(?i)(new jobs?|jobs? (you|for you)|job alert|recommended|digest|thanks for applying|application (received|submitted))`

Fields extracted for the Event: `company`.

## False positives

Near misses it must stay silent on (each is a negative sample):

- job alert digest from the same ATS (near miss) (`samples/negative/greenhouse-job-alert.eml`)
- auto-acknowledgement mentioning the role (near miss) (`samples/negative/greenhouse-application-received.eml`)
- social-network recommendations: sender not an ATS (`samples/negative/linkedin-job-recs.eml`)

## Known failures

- Recruiters who write from personal addresses or their own company domain are not covered (a separate Trigger with a different, weaker Prefilter is needed).
- Subject-only rules miss invites whose subject is generic (e.g. "Hello from Acme").
